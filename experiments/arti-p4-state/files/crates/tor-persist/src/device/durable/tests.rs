use super::*;
use crate::state_blob::Failure;
use serde::Serializer;
use std::sync::atomic::{AtomicUsize, Ordering::SeqCst};

#[derive(Clone, Copy, PartialEq)]
enum Fault {
    None,
    Before,
    Old,
    New,
    Torn,
    Commit,
    Read,
    Length,
    Mismatch,
}
struct Mock {
    disk: Arc<Mutex<Vec<u8>>>,
    fault: Arc<Mutex<Fault>>,
    writes: Arc<AtomicUsize>,
}
impl Medium for Mock {
    fn size(&self) -> io::Result<usize> {
        Ok(self.disk.lock().unwrap().len()
            + usize::from(*self.fault.lock().unwrap() == Fault::Length))
    }
    fn read(&self, out: &mut [u8]) -> io::Result<()> {
        let f = *self.fault.lock().unwrap();
        if f == Fault::Read {
            return Err(io::Error::other("read"));
        }
        out.copy_from_slice(&self.disk.lock().unwrap());
        if f == Fault::Mismatch {
            out[0] ^= 1;
        }
        Ok(())
    }
    fn set(&mut self, v: &[u8]) -> std::result::Result<(), Failure> {
        self.writes.fetch_add(1, SeqCst);
        let f = *self.fault.lock().unwrap();
        if !matches!(f, Fault::Before | Fault::Old) {
            let n = if f == Fault::Torn {
                v.len() / 2
            } else {
                v.len()
            };
            *self.disk.lock().unwrap() = v[..n].to_vec();
        }
        if matches!(f, Fault::Before | Fault::Old | Fault::New | Fault::Torn) {
            return Err(Failure {
                error: io::Error::other("set"),
                uncertain: f != Fault::Before,
            });
        }
        Ok(())
    }
    fn commit(&mut self) -> io::Result<()> {
        if *self.fault.lock().unwrap() == Fault::Commit {
            Err(io::Error::other("commit"))
        } else {
            Ok(())
        }
    }
}
#[derive(Clone)]
struct Lab {
    disk: Arc<Mutex<Vec<u8>>>,
    fault: Arc<Mutex<Fault>>,
    writes: Arc<AtomicUsize>,
}
impl Lab {
    fn new() -> Self {
        Self {
            disk: Arc::new(Mutex::new(stage(None, None).unwrap())),
            fault: Arc::new(Mutex::new(Fault::None)),
            writes: Arc::default(),
        }
    }
    fn open(&self) -> io::Result<DurableStateMgr> {
        let medium = Box::new(Mock {
            disk: self.disk.clone(),
            fault: self.fault.clone(),
            writes: self.writes.clone(),
        });
        let committed = read(&*medium)?;
        let failed = Arc::default();
        let ns = Namespace {
            medium,
            committed,
            owner: Weak::new(),
            epoch: 0,
            failed: Arc::clone(&failed),
        };
        Ok(DurableStateMgr {
            shared: Arc::new(Mutex::new(ns)),
            token: Arc::default(),
            failed,
        })
    }
}
fn observer(m: &DurableStateMgr) -> DurableStateMgr {
    DurableStateMgr {
        shared: m.shared.clone(),
        token: Arc::default(),
        failed: m.failed.clone(),
    }
}

#[test]
fn failure_boundary_and_recovery() {
    for fault in [
        Fault::Before,
        Fault::Old,
        Fault::New,
        Fault::Torn,
        Fault::Commit,
        Fault::Read,
        Fault::Length,
        Fault::Mismatch,
    ] {
        let lab = Lab::new();
        let m = lab.open().unwrap();
        let other = observer(&m);
        let h = m.clone().create_handle::<u32>("a");
        m.acquire().unwrap();
        m.store("invariant", &3).unwrap();
        h.store(&1).unwrap();
        *lab.fault.lock().unwrap() = fault;
        assert!(h.store(&2).is_err());
        if fault == Fault::Before {
            assert_eq!(other.load::<u32>("a").unwrap(), Some(1));
            assert!(h.can_store());
        } else {
            assert!(other.health().is_err() && m.try_lock().is_err() && !h.can_store());
            assert!(other.load::<u32>("absent").is_err() && h.store(&9).is_err());
        }
        drop((h, m, other));
        *lab.fault.lock().unwrap() = Fault::None;
        let recovered = lab.open();
        if fault == Fault::Torn {
            assert!(recovered.is_err());
            continue;
        }
        let m = recovered.unwrap();
        assert_eq!(m.load::<u32>("invariant").unwrap(), Some(3));
        assert_eq!(
            m.load::<u32>("a").unwrap(),
            Some(if matches!(fault, Fault::Before | Fault::Old) {
                1
            } else {
                2
            })
        );
    }
}

#[test]
fn bounds_owner_transfer_and_unchanged() {
    struct Fail;
    impl Serialize for Fail {
        fn serialize<S: Serializer>(&self, _: S) -> std::result::Result<S::Ok, S::Error> {
            Err(serde::ser::Error::custom("injected"))
        }
    }
    struct Transfer<'a>(&'a DurableStateMgr, &'a DurableStateMgr);
    impl Serialize for Transfer<'_> {
        fn serialize<S: Serializer>(&self, s: S) -> std::result::Result<S::Ok, S::Error> {
            self.0.unlock().unwrap();
            self.1.acquire().unwrap();
            self.1.unlock().unwrap();
            self.0.acquire().unwrap();
            s.serialize_u32(99)
        }
    }
    let lab = Lab::new();
    let m = lab.open().unwrap();
    let other = observer(&m);
    m.acquire().unwrap();
    let h = m.clone().create_handle("x");
    h.store(&1u32).unwrap();
    assert!(m.store("x", &Fail).is_err());
    assert!(m.store("x", &Transfer(&m, &other)).is_err());
    assert!(m.store("x", &"a".repeat(MAX_OBJECT)).is_err());
    assert_eq!(lab.writes.load(SeqCst), 1);
    assert_eq!(other.load::<u32>("x").unwrap(), Some(1));
    let full = "a".repeat(MAX_OBJECT - 2);
    for k in ["a", "b", "c"] {
        m.store(k, &full).unwrap();
    }
    m.store("a", &full).unwrap();
    assert!(m.store("d", &full).is_err());
    assert_eq!(lab.writes.load(SeqCst), 4);
    for i in 4..MAX_KEYS {
        m.store(&format!("k{i}"), &0).unwrap();
    }
    assert!(m.store("extra", &0).is_err());
    assert!(m.health().is_ok());
    drop(m);
    assert!(h.can_store());
    assert_eq!(other.try_lock().unwrap(), LockStatus::NoLock);
    drop(h);
    other.acquire().unwrap();
}

#[test]
fn malformed_envelopes() {
    let a = stage(None, Some(("a", b"1"))).unwrap();
    let b = stage(Some(&a), Some(("b", b"2"))).unwrap();
    for cut in 0..b.len() {
        assert!(validate(&b[..cut]).is_err());
    }
    let mut broken = b.clone();
    broken[HEADER + 4] ^= 1;
    assert!(validate(&broken).is_err());
    // Each structural case has a correct CRC.
    for (offset, byte) in [
        (0, 0),
        (4, 9),
        (8, b'z'),
        (16, 65),
        (18, 255),
        (22, 1),
        (HEADER, 65),
        (HEADER + 2, 255),
        (HEADER + 5 + 3, b'a'),
    ] {
        let mut v = b.clone();
        v[offset] = byte;
        let end = v.len() - 4;
        let sum = crc(&v[..end]);
        v[end..].copy_from_slice(&sum.to_le_bytes());
        assert!(validate(&v).is_err());
    }
    let c = stage(
        Some(&stage(None, Some(("b", b"2"))).unwrap()),
        Some(("a", b"1")),
    )
    .unwrap();
    assert_eq!(b, c);
    assert!(validate(&vec![0; MAX_BLOB + 1]).is_err());
}
