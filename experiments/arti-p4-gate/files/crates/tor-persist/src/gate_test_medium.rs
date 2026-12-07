//! Deterministic host-only breakpoint in the file medium.
use std::{
    io,
    sync::{Mutex, mpsc},
    time::Duration,
};

struct Breakpoint {
    stage: &'static str,
    entered: mpsc::Sender<()>,
    resume: mpsc::Receiver<bool>,
}
static ARMED: Mutex<Option<Breakpoint>> = Mutex::new(None);

pub fn arm(stage: &'static str) -> (mpsc::Receiver<()>, mpsc::Sender<bool>) {
    let (entry, entered) = mpsc::channel();
    let (resume, release) = mpsc::channel();
    let mut slot = ARMED.lock().unwrap();
    assert!(slot.is_none());
    *slot = Some(Breakpoint {
        stage,
        entered: entry,
        resume: release,
    });
    (entered, resume)
}

pub(crate) fn pause(stage: &str) -> io::Result<()> {
    let point = {
        let mut slot = ARMED.lock().unwrap();
        if slot.as_ref().is_none_or(|p| p.stage != stage) {
            return Ok(());
        }
        slot.take().unwrap()
    };
    point.entered.send(()).map_err(io::Error::other)?;
    if point
        .resume
        .recv_timeout(Duration::from_secs(5))
        .map_err(io::Error::other)?
    {
        Ok(())
    } else {
        Err(io::Error::other("injected medium failure"))
    }
}
