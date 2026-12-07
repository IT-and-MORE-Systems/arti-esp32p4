use super::*;
use std::time::Duration;
use tor_persist::{StateMgr, gate::GuardGate, gate_test_medium::arm};
use tor_rtcompat::{ToplevelBlockOn, tokio::OfflineRuntime};

#[test]
fn first_use_checkpoint() {
    // All medium injection is confined to this process's private backing file.
    let dir = tempfile::tempdir().unwrap();
    let result = std::process::Command::new(std::env::current_exe().unwrap())
        .args([
            "--exact",
            "checkpoint::tests::checkpoint_child",
            "--nocapture",
        ])
        .env("ARTI_STATE_TEST_DIR", dir.path())
        .env("ARTI_GATE_CHILD", "1")
        .status()
        .unwrap();
    assert!(result.success() && dir.path().join("passed").is_file());
}

#[test]
fn checkpoint_child() {
    if std::env::var_os("ARTI_GATE_CHILD").is_none() {
        return;
    }
    let rt = OfflineRuntime::create().unwrap();
    let owner = DurableStateMgr::provision().unwrap();
    owner.acquire().unwrap();
    owner.store("circuit_timeouts", &7).unwrap();
    let mgr =
        GuardMgr::new_checkpointed(rt.clone(), owner.clone(), &TestConfig::default()).unwrap();
    let (consensus, mds) = tor_netdir::testnet::construct_network().unwrap();
    use tor_netdir::{MdReceiver, PartialNetDir};
    let mut net = PartialNetDir::new(consensus, None);
    for md in mds {
        net.add_microdesc(md);
    }
    mgr.install_test_netdir(&net.unwrap_if_sufficient().unwrap());
    let gate = mgr.inner.lock().unwrap().gate.clone().unwrap();
    let observer = gate.status();
    let sink = AttemptSink::default();
    let timeout = Duration::from_secs(2);

    let (entered, resume) = arm("commit");
    let refused = mgr.checkpoint_selection(GuardUsage::default()).unwrap();
    entered.recv_timeout(timeout).unwrap();
    assert!(!refused.request.admit(&refused.id, &sink));
    // Hold BOTH blocking locks: worker is inside commit, test owns GuardMgr.
    let guard_lock = mgr
        .inner
        .try_lock()
        .expect("Guard lock held across storage");
    let req = refused.request();
    let t = std::time::Instant::now();
    req.cancel();
    assert!(observer.eligible());
    assert!(rt.block_on(refused.counted_attempt(&sink)).is_err());
    assert!(t.elapsed() < timeout);
    drop(guard_lock);
    rt.block_on(mgr.flush_msg_queue());
    assert_eq!(mgr.inner.lock().unwrap().abandoned_reports, 1);
    assert_eq!(sink.count(), 0);
    resume.send(true).unwrap();
    // Synchronize with readback using the namespace lock.
    let mut saved: serde_json::Value = owner.load("guards").unwrap().unwrap();
    assert!(saved["default"]["confirmed"].as_array().unwrap().is_empty());
    assert!(req.cancelled());

    let selected = mgr.checkpoint_selection(GuardUsage::default()).unwrap();
    let id = selected.id.clone();
    assert!(rt.block_on(selected.counted_attempt(&sink)).unwrap());
    rt.block_on(mgr.flush_msg_queue());
    assert_eq!(sink.count(), 1);
    mgr.store_persistent_state().unwrap();
    saved = owner.load("guards").unwrap().unwrap();
    assert!(
        saved["default"]["confirmed"]
            .as_array()
            .unwrap()
            .contains(&id)
    );

    // Capture a revision, then allow a younger snapshot to reach durable storage first.
    let older = gate.revision().unwrap();
    let old_data = saved.clone();
    saved["future_set"] = serde_json::json!({"retained":true});
    saved["default"]["future_sample"] = serde_json::json!(37);
    saved["default"]["guards"][0]["future_guard"] = serde_json::json!(true);
    let submit =
        |v: &serde_json::Value| gate.submit(gate.revision()?, v, Some(("default", id.clone())));
    let (newer, done) = submit(&saved).unwrap();
    rt.block_on(done).unwrap().unwrap();
    assert!(
        gate.submit(older, &old_data, Some(("default", id.clone())))
            .is_err()
    );
    assert!(owner.store("guards", &old_data).is_err());
    assert_eq!(
        owner.load::<serde_json::Value>("guards").unwrap().unwrap(),
        saved
    );
    assert!(!newer.admit(&serde_json::json!({"other":1}), &sink));
    assert!(newer.admit(&id, &sink));
    assert!(!newer.admit(&id, &sink));
    assert!(submit(&serde_json::json!({"default":{"guards":[]}})).is_err());

    let (entered, resume) = arm("read");
    saved["revision"] = 1.into();
    let (active, io1) = submit(&saved).unwrap();
    entered.recv_timeout(timeout).unwrap();
    rt.block_on(newer.revoked());
    assert!(!active.admit(&id, &sink));
    saved["revision"] = 2.into();
    let (queued, io2) = submit(&saved).unwrap();
    assert!(matches!(submit(&saved),Err(e) if e.kind()==io::ErrorKind::WouldBlock));
    queued.cancel();
    assert!(rt.block_on(queued.wait()).is_err());
    resume.send(true).unwrap();
    rt.block_on(io1).unwrap().unwrap();
    assert!(rt.block_on(io2).unwrap().is_err());
    assert!(!active.admit(&id, &sink) && !queued.admit(&id, &sink));
    assert_eq!(
        owner.load::<serde_json::Value>("guards").unwrap().unwrap()["revision"],
        1
    );
    assert_eq!(gate.peaks().0, 2);

    let old_stamp = gate.revision().unwrap();
    owner.unlock().unwrap();
    let other = DurableStateMgr::open_existing().unwrap();
    other.acquire().unwrap();
    other.unlock().unwrap();
    owner.acquire().unwrap();
    assert!(!observer.eligible() && submit(&saved).is_err());
    drop((mgr, gate));
    let g = GuardGate::start(&owner).unwrap();
    assert!(
        g.submit(old_stamp, &saved, Some(("default", id.clone())))
            .is_err()
    );
    let unhealthy = g.status();
    let (entered, resume) = arm("set");
    let (r, drained) = g
        .submit(g.revision().unwrap(), &saved, Some(("default", id.clone())))
        .unwrap();
    entered.recv_timeout(timeout).unwrap();
    r.cancel();
    assert!(rt.block_on(r.wait()).is_err());
    resume.send(false).unwrap();
    assert!(rt.block_on(drained).unwrap().is_err());
    assert!(unhealthy.uncertain() && !unhealthy.eligible());
    assert!(DurableStateMgr::open_existing().is_err());
    drop((owner, other, g));
    let fresh = DurableStateMgr::open_existing().unwrap();
    fresh.acquire().unwrap();
    let fresh_gate = GuardGate::start(&fresh).unwrap();
    assert!(fresh_gate.status().eligible() && !unhealthy.eligible() && !observer.eligible());
    assert!(!r.admit(&id, &sink));
    assert_eq!(rt.denied_operations(), 0);
    std::fs::write(
        std::path::PathBuf::from(std::env::var_os("ARTI_STATE_TEST_DIR").unwrap()).join("passed"),
        b"ok",
    )
    .unwrap();
}
