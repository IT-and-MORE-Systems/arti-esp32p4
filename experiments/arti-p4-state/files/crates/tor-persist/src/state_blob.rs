//! Byte I/O for the fixed state namespace. Only the namespace mutex calls set/commit/read.
use std::io;

pub(super) struct Failure {
    pub error: io::Error,
    pub uncertain: bool,
}
pub(super) trait Medium: Send {
    fn size(&self) -> io::Result<usize>;
    fn read(&self, out: &mut [u8]) -> io::Result<()>;
    fn set(&mut self, data: &[u8]) -> Result<(), Failure>;
    fn commit(&mut self) -> io::Result<()>;
}
pub(super) use platform::physical;

#[cfg(target_os = "espidf")]
mod platform {
    use super::*;
    unsafe extern "C" {
        fn state_mount(provision: bool) -> i32;
        fn state_get(out: *mut u8, len: *mut usize) -> i32;
        fn state_set(data: *const u8, len: usize) -> i32;
        fn state_commit() -> i32;
    }
    struct Nvs;
    fn check(code: i32) -> io::Result<()> {
        match code {
            0 => Ok(()),
            0x1102 => Err(io::ErrorKind::NotFound.into()), // ESP_ERR_NVS_NOT_FOUND
            n => Err(io::Error::other(format!("tor_state NVS error {n:#x}"))),
        }
    }
    pub(crate) fn physical(provision: bool) -> io::Result<Box<dyn Medium>> {
        // CURRENT serializes mount/recovery and guarantees previous sessions have expired.
        check(unsafe { state_mount(provision) })?;
        Ok(Box::new(Nvs))
    }
    impl Medium for Nvs {
        fn size(&self) -> io::Result<usize> {
            let mut size = 0;
            check(unsafe { state_get(std::ptr::null_mut(), &mut size) })?;
            Ok(size)
        }
        fn read(&self, out: &mut [u8]) -> io::Result<()> {
            let mut len = out.len();
            check(unsafe { state_get(out.as_mut_ptr(), &mut len) })?;
            if len != out.len() {
                return Err(io::ErrorKind::InvalidData.into());
            }
            Ok(())
        }
        fn set(&mut self, data: &[u8]) -> Result<(), Failure> {
            // Once inside nvs_set_blob even an error can require recovery.
            check(unsafe { state_set(data.as_ptr(), data.len()) }).map_err(|error| Failure {
                error,
                uncertain: true,
            })
        }
        fn commit(&mut self) -> io::Result<()> {
            check(unsafe { state_commit() })
        }
    }
}

/// Single-process host laboratory adapter. The test driver serializes subprocesses.
#[cfg(not(target_os = "espidf"))]
mod platform {
    use super::*;
    use std::{
        fs::{File, OpenOptions},
        io::{Read, Write},
        path::PathBuf,
    };
    struct FileBlob {
        path: PathBuf,
        pending: Option<File>,
    }
    pub(crate) fn physical(_: bool) -> io::Result<Box<dyn Medium>> {
        let path = std::env::var_os("ARTI_STATE_TEST_DIR")
            .ok_or_else(|| io::Error::other("missing host test directory"))?;
        Ok(Box::new(FileBlob {
            path: PathBuf::from(path).canonicalize()?.join("snapshot.bin"),
            pending: None,
        }))
    }
    impl Medium for FileBlob {
        fn size(&self) -> io::Result<usize> {
            std::fs::metadata(&self.path)?
                .len()
                .try_into()
                .map_err(|_| io::ErrorKind::InvalidData.into())
        }
        fn read(&self, out: &mut [u8]) -> io::Result<()> {
            let mut f = File::open(&self.path)?;
            f.read_exact(out)?;
            if f.read(&mut [0])? != 0 {
                return Err(io::ErrorKind::InvalidData.into());
            }
            Ok(())
        }
        fn set(&mut self, bytes: &[u8]) -> Result<(), Failure> {
            let mut f = OpenOptions::new()
                .create(true)
                .write(true)
                .truncate(true)
                .open(&self.path)
                .map_err(|error| Failure {
                    error,
                    uncertain: false,
                })?;
            f.write_all(bytes).map_err(|error| Failure {
                error,
                uncertain: true,
            })?;
            self.pending = Some(f);
            Ok(())
        }
        fn commit(&mut self) -> io::Result<()> {
            self.pending
                .take()
                .ok_or_else(|| io::Error::other("no pending write"))?
                .sync_all()
        }
    }
}
