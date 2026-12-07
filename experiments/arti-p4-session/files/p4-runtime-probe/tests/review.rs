#![cfg(all(windows, feature = "session-test"))]
//! Each case owns a fresh process, namespace, status queue and real maintenance task.
#[path = "support/fixture.rs"]
mod fixture;
use arti_client::TorClient;
use serde_json::Value;
use std::{
    path::PathBuf,
    process::Command,
    time::{Duration, Instant},
};
use tor_persist::{
    DurableStateMgr, StateMgr,
    gate_test_medium::arm,
    session::{Key, Phase},
};
use tor_rtcompat::{ToplevelBlockOn, tokio::OfflineRuntime};

fn isolated(name: &str, work: impl FnOnce()) {
    if std::env::var("ARTI_REVIEW_CASE").as_deref() == Ok(name) {
        fixture::seed();
        work();
        return;
    }
    let base = PathBuf::from(std::env::var_os("ARTI_STATE_TEST_DIR").unwrap());
    let dir = base.join(format!("{}-{name}", std::process::id()));
    std::fs::create_dir(&dir).unwrap();
    let result = Command::new(std::env::current_exe().unwrap())
        .args(["--exact", name, "--nocapture"])
        .env("ARTI_STATE_TEST_DIR", dir)
        .env("ARTI_REVIEW_CASE", name)
        .status()
        .unwrap();
    assert!(result.success(), "{name} child failed");
}

fn fairness(key: Key) {
    let rt = OfflineRuntime::create_lab().unwrap();
    let client = TorClient::create_device_offline(rt.clone()).unwrap();
    let session = client.session();
    let observer = DurableStateMgr::open_existing().unwrap();
    session.advance_lab_revision().unwrap();
    session.note_completed(Duration::from_secs(3)).unwrap();
    let (in_commit, resume_io) = arm("commit");
    let started = session.maintain(key).unwrap();
    in_commit.recv_timeout(Duration::from_secs(3)).unwrap();
    let (dispatched, resume_dispatch) = session.hold_next_trigger();
    let queued = [
        session.maintain(key).unwrap(),
        session.maintain(key).unwrap(),
    ];
    session.expire_test_tick();
    resume_io.send(true).unwrap();
    rt.block_on(dispatched).unwrap();
    let refill = session.maintain(key).unwrap();
    // Exactly one ordinary write has finished. Its successor has been selected
    // but cannot capture yet. A verified opposite key must come from the timer.
    let verified = match key {
        Key::Guards => observer
            .load::<Value>("circuit_timeouts")
            .unwrap()
            .is_some_and(|s| s["histogram"].as_array().is_some_and(|h| !h.is_empty())),
        Key::Timeouts => observer.load::<Value>("guards").unwrap().unwrap()["lab_revision"] == 1,
    };
    resume_dispatch.send(()).unwrap();
    for reply in [started, refill] {
        rt.block_on(reply).unwrap().unwrap();
    }
    for reply in queued {
        rt.block_on(reply).unwrap().unwrap();
    }
    rt.block_on(session.close().unwrap()).unwrap().unwrap();
    assert_eq!(session.status().phase(), Phase::Closed);
    assert!(verified, "expired timer lost to the next queued trigger");
}
#[test]
fn guard_trigger_backlog() {
    isolated("guard_trigger_backlog", || fairness(Key::Guards))
}
#[test]
fn timeout_trigger_backlog() {
    isolated("timeout_trigger_backlog", || fairness(Key::Timeouts))
}

fn final_order(early: bool) {
    let rt = OfflineRuntime::create_lab().unwrap();
    let client = TorClient::create_device_offline(rt.clone()).unwrap();
    let session = client.session();
    let health = session.status();
    let resume_daemon = rt.block_on(session.hold_reports());
    let selection = session.select(Default::default()).unwrap();
    let handle = selection.handle();
    let mut held = None;
    let mut publishing = None;
    if early {
        held = Some(rt.block_on(selection.connect(async { Ok(()) })).unwrap());
    } else {
        let mut selection = selection;
        let (entered, resume) = selection.hold_publication();
        let task = rt.block_on(async { tokio::spawn(selection.connect(async { Ok(()) })) });
        rt.block_on(entered).unwrap();
        publishing = Some((resume, task));
    }
    assert!(handle.active());
    assert_eq!(session.report_progress(), (false, 0, 0));
    // Keep an unattempted monitor alive through physical join, too.
    let unattempted = session.select(Default::default()).unwrap();
    let now = Instant::now();
    let waiter = session.close().unwrap();
    assert!(!handle.active() && now.elapsed() < Duration::from_millis(500));
    let waiter = if early {
        drop(waiter);
        None
    } else {
        Some(waiter)
    };
    // On the reviewed implementation Closed is the witness that final capture
    // finished too early. The fix exposes the enqueued barrier as the other witness.
    while !session.report_progress().0 && health.phase() != Phase::Closed {
        assert!(
            now.elapsed() < Duration::from_secs(5),
            "no final capture or FIFO fence"
        );
        std::thread::yield_now();
    }
    let premature = health.phase() == Phase::Closed;
    if let Some((resume, task)) = publishing {
        resume.send(()).unwrap();
        held = Some(rt.block_on(task).unwrap().unwrap());
    }
    resume_daemon();
    if let Some(waiter) = waiter {
        rt.block_on(waiter).unwrap().unwrap();
    }
    while health.phase() != Phase::Closed {
        assert!(
            now.elapsed() < Duration::from_secs(5),
            "drain did not finish"
        );
        std::thread::yield_now();
    }
    assert!(rt.block_on(held.unwrap().finish()).is_err());
    drop(unattempted);
    let (_, abandoned, successes) = session.report_progress();
    drop(client);
    let fresh = DurableStateMgr::open_existing().unwrap();
    // A daemon iteration may still be releasing a short-lived component clone.
    let deadline = Instant::now() + Duration::from_secs(5);
    while let Err(e) = fresh.acquire() {
        assert!(Instant::now() < deadline, "namespace reacquisition: {e}");
        std::thread::yield_now();
    }
    let guards = fresh.load::<Value>("guards").unwrap().unwrap();
    let member = &guards["default"]["guards"][0];
    let confirmed = guards["default"]["confirmed"].as_array().unwrap();
    println!(
        "closed_while_paused={premature}, applied_successes={successes}, persisted_confirmations={}",
        confirmed.len()
    );
    assert_eq!(
        confirmed.contains(&member["id"]),
        early,
        "durable Guard confirmation at FIFO cutoff"
    );
    assert_eq!(!member["confirmed_at"].is_null(), early);
    assert!(!premature, "Closed while status daemon paused");
    assert_eq!((abandoned, successes), (0, usize::from(early)));
}
#[test]
fn queued_success_at_close() {
    isolated("queued_success_at_close", || final_order(true))
}
#[test]
fn publication_after_cutoff() {
    isolated("publication_after_cutoff", || final_order(false))
}
