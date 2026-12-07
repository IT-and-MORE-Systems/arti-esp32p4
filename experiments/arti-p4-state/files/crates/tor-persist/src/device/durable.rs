//! Single-blob state store. The registry coordinates the one physical namespace.
use super::{Candidate, MAX_KEY, MAX_KEYS, MAX_OBJECT, MAX_TOTAL, RamSession};
use crate::err::{Action, Resource};
use crate::state_blob::{Medium, physical};
use crate::{Error, ErrorSource, LockStatus, Result, StateMgr};
use serde::{
    Serialize,
    de::{DeserializeOwned, IgnoredAny},
};
use std::{
    io,
    sync::{
        Arc, Mutex, TryLockError, Weak,
        atomic::{AtomicBool, Ordering},
    },
};

const ID: &[u8; 16] = b"ARTI\x01tor_state\0\0";
const HEADER: usize = ID.len() + 2 + 4 + 1;
const MAX_BLOB: usize = HEADER + MAX_KEYS * 3 + MAX_TOTAL + 4;

fn invalid() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, "invalid state snapshot")
}
fn unhealthy() -> io::Error {
    io::Error::other("state recovery required")
}
fn reserve(n: usize) -> io::Result<Vec<u8>> {
    let mut bytes = Vec::new();
    bytes
        .try_reserve_exact(n)
        .map_err(|_| io::ErrorKind::OutOfMemory)?;
    Ok(bytes)
}
fn crc(data: &[u8]) -> u32 {
    let mut x = !0u32;
    for &b in data {
        x ^= u32::from(b);
        for _ in 0..8 {
            x = (x >> 1) ^ (0xedb88320 & 0u32.wrapping_sub(x & 1));
        }
    }
    !x
}

/// Iterator over the record area. Validation accounts for every byte before publication.
fn records(mut input: &[u8]) -> impl Iterator<Item = io::Result<(&str, &[u8])>> {
    std::iter::from_fn(move || {
        if input.is_empty() {
            return None;
        }
        let current = std::mem::take(&mut input);
        Some((|| {
            let hdr = current.get(..3).ok_or_else(invalid)?;
            let k = usize::from(hdr[0]);
            let v = usize::from(u16::from_le_bytes([hdr[1], hdr[2]]));
            let key = std::str::from_utf8(current.get(3..3 + k).ok_or_else(invalid)?)
                .map_err(|_| invalid())?;
            let value = current.get(3 + k..3 + k + v).ok_or_else(invalid)?;
            if k > MAX_KEY || v == 0 || v > MAX_OBJECT || RamSession::validate_key(key).is_err() {
                return Err(invalid());
            }
            input = &current[3 + k + v..];
            Ok((key, value))
        })())
    })
}

fn validate(blob: &[u8]) -> io::Result<()> {
    if !(HEADER + 4..=MAX_BLOB).contains(&blob.len()) || !blob.starts_with(ID) {
        return Err(invalid());
    }
    let end = blob.len() - 4;
    let count = u16::from_le_bytes(blob[16..18].try_into().unwrap()) as usize;
    let size = u32::from_le_bytes(blob[18..22].try_into().unwrap()) as usize;
    if count > MAX_KEYS
        || size > MAX_TOTAL
        || HEADER + size + 3 * count != end
        || blob[end..] != crc(&blob[..end]).to_le_bytes()
    {
        return Err(invalid());
    }
    let mut previous = "";
    let mut actual = 0;
    let mut guards_present = false;
    for record in records(&blob[HEADER..end]) {
        let (key, _) = record?;
        if key <= previous {
            return Err(invalid());
        }
        guards_present |= key == "guards";
        previous = key;
        actual += 1;
    }
    if actual != count || blob[22] != u8::from(guards_present) {
        return Err(invalid());
    }
    Ok(())
}

fn append(out: &mut Vec<u8>, k: &str, v: &[u8]) {
    out.push(k.len() as u8);
    out.extend_from_slice(&(v.len() as u16).to_le_bytes());
    out.extend_from_slice(k.as_bytes());
    out.extend_from_slice(v);
}

/// Merge a single replacement into canonical key order without copying the old map.
fn stage(old: Option<&[u8]>, replacement: Option<(&str, &[u8])>) -> io::Result<Vec<u8>> {
    let body = old.map_or(&[][..], |v| &v[HEADER..v.len() - 4]);
    let (mut count, mut total) = (0, 0);
    for record in records(body) {
        let (k, v) = record?;
        if replacement.is_none_or(|(key, _)| key != k) {
            count += 1;
            total += k.len() + v.len();
        }
    }
    if let Some((k, v)) = replacement {
        count += 1;
        total += k.len() + v.len();
    }
    if count > MAX_KEYS || total > MAX_TOTAL {
        return Err(io::ErrorKind::StorageFull.into());
    }
    let mut out = reserve(HEADER + count * 3 + total + 4)?;
    out.extend_from_slice(ID);
    out.extend_from_slice(&(count as u16).to_le_bytes());
    out.extend_from_slice(&(total as u32).to_le_bytes());
    let guards_written =
        old.is_some_and(|b| b[22] == 1) || replacement.is_some_and(|(key, _)| key == "guards");
    out.push(u8::from(guards_written));
    let mut pending = replacement;
    for record in records(body) {
        let (k, v) = record?;
        if let Some((key, value)) = pending {
            if key <= k {
                append(&mut out, key, value);
                pending = None;
            }
            if key == k {
                continue;
            }
        }
        append(&mut out, k, v);
    }
    if let Some((k, v)) = pending {
        append(&mut out, k, v);
    }
    let sum = crc(&out);
    out.extend_from_slice(&sum.to_le_bytes());
    validate(&out)?;
    Ok(out)
}

fn read(medium: &dyn Medium) -> io::Result<Vec<u8>> {
    let len = medium.size()?;
    if !(HEADER + 4..=MAX_BLOB).contains(&len) {
        return Err(invalid());
    }
    let mut out = reserve(len)?;
    out.resize(len, 0);
    medium.read(&mut out)?;
    validate(&out)?;
    Ok(out)
}

struct Namespace {
    medium: Box<dyn Medium>,
    committed: Vec<u8>,
    owner: Weak<AtomicBool>,
    epoch: u64,
    failed: Arc<AtomicBool>,
}
impl Namespace {
    fn check(&self) -> io::Result<()> {
        if self.failed.load(Ordering::Acquire) {
            Err(unhealthy())
        } else {
            Ok(())
        }
    }

    fn persist(&mut self, staged: Vec<u8>) -> io::Result<()> {
        // Reserve readback before the first potentially mutating call.
        let mut verified = reserve(staged.len())?;
        verified.resize(staged.len(), 0);
        if let Err(failure) = self.medium.set(&staged) {
            self.failed.store(failure.uncertain, Ordering::Release);
            return Err(failure.error);
        }
        let verified_write = (|| {
            self.medium.commit()?;
            if self.medium.size()? != verified.len() {
                return Err(invalid());
            }
            self.medium.read(&mut verified)?;
            if verified != staged {
                return Err(invalid());
            }
            Ok(())
        })();
        if let Err(e) = verified_write {
            self.failed.store(true, Ordering::Release);
            return Err(e);
        }
        self.committed = staged;
        Ok(())
    }
}

type Shared = Arc<Mutex<Namespace>>;
static CURRENT: Mutex<Weak<Mutex<Namespace>>> = Mutex::new(Weak::new());

/// Exclusive writer capability for the fixed, durable laboratory namespace.
#[derive(Clone)]
pub struct DurableStateMgr {
    shared: Shared,
    token: Arc<AtomicBool>,
    failed: Arc<AtomicBool>,
}
impl std::fmt::Debug for DurableStateMgr {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("DurableStateMgr")
    }
}
fn err(action: Action, e: impl Into<ErrorSource>) -> Error {
    Error::new(e.into(), action, Resource::Manager)
}

impl DurableStateMgr {
    /// Recover and validate the existing snapshot on first open after all sessions close.
    pub fn open_existing() -> Result<Self> {
        Self::open(false).map_err(|e| err(Action::Loading, e))
    }
    /// First provisioning is explicit and refuses to replace an existing snapshot.
    pub fn provision() -> Result<Self> {
        Self::open(true).map_err(|e| err(Action::Storing, e))
    }
    fn open(provision: bool) -> io::Result<Self> {
        let mut registry = CURRENT.lock().map_err(|_| unhealthy())?;
        let shared = if let Some(shared) = registry.upgrade() {
            shared.lock().map_err(|_| unhealthy())?.check()?;
            if provision {
                return Err(io::ErrorKind::AlreadyExists.into());
            }
            shared
        } else {
            let medium = physical(provision)?;
            let mut ns = Namespace {
                medium,
                committed: Vec::new(),
                owner: Weak::new(),
                epoch: 0,
                failed: Arc::default(),
            };
            if provision {
                match ns.medium.size() {
                    Err(e) if e.kind() == io::ErrorKind::NotFound => {
                        ns.persist(stage(None, None)?)?
                    }
                    Err(e) => return Err(e),
                    Ok(_) => return Err(io::ErrorKind::AlreadyExists.into()),
                }
            } else {
                ns.committed = read(&*ns.medium)?;
                // Check the adapter representation before publishing a recovered namespace.
                // Typed schema checks belong to the owning Arti component.
                for record in records(&ns.committed[HEADER..ns.committed.len() - 4]) {
                    serde_json::from_slice::<IgnoredAny>(record?.1).map_err(|_| invalid())?;
                }
            }
            let shared = Arc::new(Mutex::new(ns));
            *registry = Arc::downgrade(&shared);
            shared
        };
        let failed = shared.lock().map_err(|_| unhealthy())?.failed.clone();
        Ok(Self {
            shared,
            token: Arc::default(),
            failed,
        })
    }
    fn lock(&self) -> io::Result<std::sync::MutexGuard<'_, Namespace>> {
        let ns = self.shared.lock().map_err(|_| unhealthy())?;
        ns.check()?;
        Ok(ns)
    }
    /// Storage gate for the offline constructor and later lifecycle integration.
    pub fn health(&self) -> Result<()> {
        self.lock().map(drop).map_err(|e| err(Action::Loading, e))
    }
    /// Acquire the constructor's exclusive capability.
    pub fn acquire(&self) -> Result<()> {
        if self.try_lock()?.held() {
            Ok(())
        } else {
            Err(err(Action::Locking, ErrorSource::AlreadyLocked))
        }
    }
    fn owner_epoch(&self, ns: &Namespace) -> Result<u64> {
        if ns.owner.ptr_eq(&Arc::downgrade(&self.token)) {
            Ok(ns.epoch)
        } else {
            Err(err(Action::Storing, ErrorSource::NoLock))
        }
    }
}

impl StateMgr for DurableStateMgr {
    fn load<D: DeserializeOwned>(&self, key: &str) -> Result<Option<D>> {
        let error = |e| err(Action::Loading, e);
        RamSession::validate_key(key).map_err(error)?;
        let bytes = {
            let ns = self.lock().map_err(|e| error(e.into()))?;
            let mut found = None;
            for record in records(&ns.committed[HEADER..ns.committed.len() - 4]) {
                let (k, v) = record.map_err(|e| error(e.into()))?;
                if k == key {
                    let mut copy = reserve(v.len()).map_err(|e| error(e.into()))?;
                    copy.extend_from_slice(v);
                    found = Some(copy);
                    break;
                }
            }
            found
        };
        bytes
            .map(|v| serde_json::from_slice(&v))
            .transpose()
            .map_err(|e| {
                if let Ok(ns) = self.shared.lock() {
                    ns.failed.store(true, Ordering::Release);
                }
                error(e.into())
            })
    }

    fn store<S: Serialize>(&self, key: &str, val: &S) -> Result<()> {
        let error = |e| err(Action::Storing, e);
        RamSession::validate_key(key).map_err(error)?;
        let epoch = self.owner_epoch(&*self.lock().map_err(|e| error(e.into()))?)?;
        let mut candidate = Candidate::default();
        let result = serde_json::to_writer(&mut candidate, val);
        if let Some(kind) = candidate.failed {
            return Err(error(io::Error::from(kind).into()));
        }
        result.map_err(|e| error(e.into()))?;
        serde_json::from_slice::<IgnoredAny>(&candidate.bytes).map_err(|e| error(e.into()))?;
        let mut ns = self.lock().map_err(|e| error(e.into()))?;
        if self.owner_epoch(&ns)? != epoch {
            return Err(error(ErrorSource::NoLock));
        }
        let staged = stage(Some(&ns.committed), Some((key, &candidate.bytes)))
            .map_err(|e| error(e.into()))?;
        if staged != ns.committed {
            ns.persist(staged).map_err(|e| error(e.into()))?;
        }
        Ok(())
    }
    fn can_store(&self) -> bool {
        self.lock().is_ok_and(|ns| self.owner_epoch(&ns).is_ok())
    }
    fn try_lock(&self) -> Result<LockStatus> {
        let mut ns = match self.shared.try_lock() {
            Ok(ns) => ns,
            Err(TryLockError::WouldBlock) if self.failed.load(Ordering::Acquire) => {
                return Err(err(Action::Locking, unhealthy()));
            }
            Err(TryLockError::WouldBlock) => {
                return Ok(if self.token.load(Ordering::Acquire) {
                    LockStatus::AlreadyHeld
                } else {
                    LockStatus::NoLock
                });
            }
            Err(_) => return Err(err(Action::Locking, unhealthy())),
        };
        ns.check().map_err(|e| err(Action::Locking, e))?;
        if self.token.load(Ordering::Acquire) {
            return Ok(LockStatus::AlreadyHeld);
        }
        if ns.owner.strong_count() != 0 {
            return Ok(LockStatus::NoLock);
        }
        ns.epoch = ns
            .epoch
            .checked_add(1)
            .ok_or_else(|| err(Action::Locking, unhealthy()))?;
        ns.owner = Arc::downgrade(&self.token);
        self.token.store(true, Ordering::Release);
        Ok(LockStatus::NewlyAcquired)
    }
    fn unlock(&self) -> Result<()> {
        let mut ns = self.lock().map_err(|e| err(Action::Locking, e))?;
        if ns.owner.ptr_eq(&Arc::downgrade(&self.token)) {
            ns.owner = Weak::new();
            self.token.store(false, Ordering::Release);
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests;
