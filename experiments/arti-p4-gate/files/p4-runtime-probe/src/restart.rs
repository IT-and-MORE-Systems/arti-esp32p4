use serde_json::{Value, json};
use std::time::Duration;
use tor_persist::gate::{AttemptSink, GuardGate};

unsafe extern "C" {
    fn state_writer_image() -> bool;
    fn state_set_calls() -> u32;
    fn state_external_sets() -> u32;
    fn gate_now() -> u32;
    fn gate_arm();
    fn gate_enter() -> u32;
    fn gate_exit() -> u32;
    fn gate_worker_metrics(out: *mut u32);
}

fn fixture_id() -> Value {
    // Public, artificial identities. No contact address is needed by the counted sink.
    json!({"ed25519":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA",
           "rsa":"0000000000000000000000000000000000000000"})
}
fn initialize() -> io::Result<()> {
    let owner = DurableStateMgr::provision().map_err(io::Error::other)?;
    owner.acquire().map_err(io::Error::other)?;
    let guard = json!({"id":fixture_id(),"orports":[],"confirmed_at":null,"unlisted_since":null,"added_at":"2026-01-01T00:00:00Z"});
    let sets = json!({"default":{"guards":[guard],"confirmed":[]},"lab_revision":0});
    owner.store("guards", &sets).map_err(io::Error::other)?;
    for (key, n) in [
        ("pad0", 16340),
        ("pad1", 16340),
        ("pad2", 16340),
        ("pad3", 15900),
    ] {
        owner.store(key, &"x".repeat(n)).map_err(io::Error::other)?;
    }
    Ok(())
}

fn restart(runtime: &OfflineRuntime) -> io::Result<()> {
    let provision = unsafe { state_writer_image() };
    event(c"provision_mode", i64::from(provision));
    phase(30, 0);
    if provision {
        initialize()?;
    }
    let observer = DurableStateMgr::open_existing().map_err(io::Error::other)?;
    phase(34, 0);
    let client = TorClient::create_device_offline(runtime.clone()).map_err(io::Error::other)?;
    let owner = client.lab_state();
    check(
        matches!(
            observer.try_lock().map_err(io::Error::other)?,
            LockStatus::NoLock
        ),
        "exclusive owner",
    )?;
    boundaries(runtime, &client)?;
    tor_guardmgr::validate_fixture(owner)?;
    let mut sets: Value = owner
        .load("guards")
        .map_err(io::Error::other)?
        .ok_or_else(|| io::Error::other("missing fixture"))?;
    let initial = sets["lab_revision"]
        .as_u64()
        .ok_or_else(|| io::Error::other("missing revision"))?;
    for (key, n) in [
        ("pad0", 16340),
        ("pad1", 16340),
        ("pad2", 16340),
        ("pad3", 15900),
    ] {
        let v = owner
            .load::<String>(key)
            .map_err(io::Error::other)?
            .ok_or_else(|| io::Error::other("missing pad"))?;
        check(
            v.len() == n && v.bytes().all(|b| b == b'x'),
            "padding mismatch",
        )?;
    }
    let gate = GuardGate::start(owner)?;
    let status = gate.status();
    let sink = AttemptSink::default();
    let id = fixture_id();
    let before = unsafe { state_set_calls() };
    let (first, done) = gate.submit(gate.revision()?, &sets, Some(("default", id.clone())))?;
    runtime.block_on(async {
        first.wait().await?;
        done.await.map_err(io::Error::other)?
    })?;
    check(
        first.admit(&id, &sink) && unsafe { state_set_calls() } == before,
        "existing checkpoint reuse",
    )?;
    phase(31, 0);
    // Each row is emitted by main only after the actual worker has drained.
    for i in 1..=12 {
        sets["lab_revision"] = json!(
            initial
                .checked_add(i)
                .ok_or_else(|| io::Error::other("revision exhausted"))?
        );
        unsafe { gate_arm() };
        let (req, done) = gate.submit(gate.revision()?, &sets, Some(("default", id.clone())))?;
        let generation = req.generation();
        let waiter = req.clone();
        let cancel = req.clone();
        let health = status.clone();
        let (due, call, returned, completed, interrupted, observed) = runtime.block_on(async {
            let waiter = tokio::spawn(async move {
                let result = waiter.wait().await;
                let completed = unsafe { gate_now() };
                (
                    completed,
                    result.is_err_and(|e| e.kind() == io::ErrorKind::Interrupted),
                )
            });
            let requester = tokio::spawn(async move {
                let entered = loop {
                    let t = unsafe { gate_enter() };
                    if t != 0 {
                        break t;
                    }
                    tokio::time::sleep(Duration::from_millis(1)).await;
                };
                let due = entered + 30_000;
                let delay = due.saturating_sub(unsafe { gate_now() });
                if delay != 0 {
                    tokio::time::sleep(Duration::from_micros(delay.into())).await;
                }
                let query = unsafe { gate_now() };
                let ok = health.eligible();
                let observed = unsafe { gate_now() } - query;
                let call = unsafe { gate_now() };
                cancel.cancel();
                let returned = unsafe { gate_now() };
                check(ok, "storage health")?;
                Ok::<_, io::Error>((due, call, returned, observed))
            });
            let (due, call, returned, observed) = requester.await.map_err(io::Error::other)??;
            let (completed, interrupted) = waiter.await.map_err(io::Error::other)?;
            done.await.map_err(io::Error::other)??;
            Ok::<_, io::Error>((due, call, returned, completed, interrupted, observed))
        })?;
        let (enter, exit) = unsafe { (gate_enter(), gate_exit()) };
        let stale = req.admit(&id, &sink);
        let mut metrics = [0; 6];
        unsafe { gate_worker_metrics(metrics.as_mut_ptr()) };
        println!(
            "SG27 {}",
            json!({"event":"trial","trial":i,"generation":generation,"set_enter":enter,
            "revision":sets["lab_revision"],"overlap":enter <= call && call < exit,"set_exit":exit,"due":due,"call":call,"returned":returned,"completed":completed,
            "wait_cancelled":interrupted,"query_us":observed,"write_ok":true,"healthy":status.eligible(),"cancelled":req.cancelled(),
            "admitted":stale,"count":sink.count(),"worker":metrics})
        );
        check(
            !stale && req.cancelled() && status.eligible(),
            "stale activation",
        )?;
    }
    let (jobs, bytes) = gate.peaks();
    event(c"peak_jobs", jobs as i64);
    event(c"peak_payload_bytes", bytes as i64);
    let start = unsafe { gate_now() };
    drop(gate);
    event(c"join_us", (unsafe { gate_now() } - start).into());
    check(!status.eligible() && !status.uncertain(), "retirement")?;
    check(
        owner.load::<Value>("guards").map_err(io::Error::other)? == Some(sets),
        "final durable fixture",
    )?;
    event(c"nvs_set_calls", unsafe { state_set_calls() }.into());
    event(
        c"external_set_buffers",
        unsafe { state_external_sets() }.into(),
    );
    phase(32, 0);
    drop(client);
    observer.acquire().map_err(io::Error::other)?;
    Ok(())
}
