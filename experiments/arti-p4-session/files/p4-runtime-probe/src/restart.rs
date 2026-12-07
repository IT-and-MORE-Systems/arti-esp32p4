use serde_json::{Value, json};
use std::time::Duration;
use tor_persist::session::{Key, Operation, Phase};

unsafe extern "C" {
    fn state_writer_image() -> bool;
    fn state_set_calls() -> u32;
    fn state_external_sets() -> u32;
    fn gate_now() -> u32;
    fn gate_bytes() -> u32;
    fn session_stack_free() -> u32;
    fn session_join_metrics(out: *mut u32);
    fn gate_arm();
    fn gate_enter() -> u32;
    fn gate_exit() -> u32;
    fn gate_worker_metrics(out: *mut u32);
}
fn now() -> u32 {
    unsafe { gate_now() }
}
fn fixture_id() -> Value {
    json!({"ed25519":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","rsa":"0000000000000000000000000000000000000000"})
}
// Explicit migration image only. No erase, provision, or load-error fallback.
fn migrate() -> io::Result<()> {
    let owner = DurableStateMgr::open_existing().map_err(io::Error::other)?;
    owner.acquire().map_err(io::Error::other)?;
    let mut sets: Value = owner
        .load("guards")
        .map_err(io::Error::other)?
        .ok_or_else(|| io::Error::other("missing fixture"))?;
    let guard = &mut sets["default"]["guards"][0];
    check(
        guard["id"] == fixture_id() && guard["orports"] == json!([]),
        "previous fixture",
    )?;
    guard["orports"] = json!(["192.0.2.1:9001"]);
    owner
        .store("pad3", &"x".repeat(15000))
        .map_err(io::Error::other)?;
    owner.store("guards", &sets).map_err(io::Error::other)
}
async fn open_op(client: &TorClient<OfflineRuntime>) -> io::Result<Operation> {
    client
        .session()
        .select(Default::default())?
        .attempt(async { Ok(()) })
        .await
}
async fn progress(ops: &mut [Operation]) -> io::Result<u32> {
    let (send, mut recv) = tokio::sync::mpsc::channel(1);
    let mut count = 0;
    for op in ops {
        let generation = op.handle().generation();
        send.try_send(generation).map_err(io::Error::other)?;
        check(
            op.run(recv.recv()).await? == Some(generation),
            "sibling channel",
        )?;
        count += 1;
    }
    Ok(count)
}
async fn trial(
    c: std::sync::Arc<TorClient<OfflineRuntime>>,
    health: tor_persist::session::Status,
    mut ops: Vec<Operation>,
    i: u64,
) -> io::Result<(Vec<Operation>, Value)> {
    let mut victim = ops.remove(0);
    let cancel = victim.handle();
    let generation = cancel.generation();
    let siblings: Vec<_> = ops.iter().map(|o| o.handle().generation()).collect();
    let waiter = tokio::spawn(async move {
        let result = victim.run(std::future::pending::<()>()).await;
        (
            now(),
            result.is_err_and(|e| e.kind() == io::ErrorKind::Interrupted),
        )
    });
    let guard = i % 2 == 1;
    let revision = if guard {
        c.session().advance_lab_revision()?
    } else {
        c.session()
            .note_completed(Duration::from_millis(1000 + i * 70))?;
        0
    };
    unsafe { gate_arm() };
    let mut heartbeat = Vec::with_capacity(128);
    let start = now();
    let mut prior = start;
    let mut gap = 0;
    let mut beats = 0;
    let done = c
        .session()
        .maintain(if guard { Key::Guards } else { Key::Timeouts })?;
    let enter = loop {
        let t = unsafe { gate_enter() };
        if t != 0 {
            break t;
        }
        tokio::time::sleep(Duration::from_millis(1)).await;
        check(now() - start < 2_000_000, "expected changed set")?;
    };
    let due = enter + 30000;
    let mut before = 0;
    let mut progress_time = 0;
    while now() < due {
        before += progress(&mut ops).await?;
        progress_time = now();
        tokio::time::sleep(Duration::from_millis(1)).await;
        let tick = now();
        gap = gap.max(tick - prior);
        prior = tick;
        beats += 1;
        check(heartbeat.len() < 128, "heartbeat trace capacity")?;
        heartbeat.push(tick);
    }
    let query = now();
    check(health.phase() == Phase::Running, "health")?;
    let call = now();
    cancel.cancel();
    let returned = now();
    let (completed, interrupted) = waiter.await.map_err(io::Error::other)?;
    let after = progress(&mut ops).await?;
    let sibling_time = now();
    let mut done = std::pin::pin!(done);
    loop {
        tokio::select! {biased;
            result=&mut done=>{result.map_err(io::Error::other)??;break;}
            _=tokio::time::sleep(Duration::from_millis(1))=>{}
        }
        let tick = now();
        gap = gap.max(tick - prior);
        prior = tick;
        beats += 1;
        check(heartbeat.len() < 128, "heartbeat trace capacity")?;
        heartbeat.push(tick);
    }
    let physical = now();
    gap = gap.max(physical - prior);
    let end = unsafe { gate_exit() };
    let replacement = open_op(&c).await?;
    cancel.cancel();
    check(
        !cancel.active() && replacement.handle().active(),
        "stale slot cancellation",
    )?;
    let replacement_id = replacement.handle().generation();
    ops.push(replacement);
    let mut worker = [0; 6];
    unsafe { gate_worker_metrics(worker.as_mut_ptr()) };
    let row = json!({"event":"trial","trial":i,"guard":guard,"revision":revision,"generation":generation,
                "siblings":siblings,"replacement":replacement_id,"set_enter":enter,"set_exit":end,"due":due,
                "call":call,"returned":returned,"completed":completed,"physical":physical,"overlap":call<end,
                "set_bytes":unsafe{gate_bytes()},"start":start,"ticks":heartbeat,"progress_time":progress_time,"active_after":ops.iter().filter(|o|o.handle().active()).count(),"runtime_stack":unsafe{session_stack_free()},"query_us":call-query,"cancelled":interrupted,"write_ok":true,"before":before,"after":after,
                "sibling_time":sibling_time,"beats":beats,"max_gap":gap,"worker":worker});
    Ok::<_, io::Error>((ops, row))
}

fn restart(runtime: &OfflineRuntime) -> io::Result<()> {
    let migrating = unsafe { state_writer_image() };
    event(c"migration_mode", migrating.into());
    phase(30, 0);
    if migrating {
        migrate()?;
    }
    let observer = DurableStateMgr::open_existing().map_err(io::Error::other)?;
    phase(34, 0);
    let client = TorClient::create_device_offline(runtime.clone()).map_err(io::Error::other)?;
    check(
        matches!(
            observer.try_lock().map_err(io::Error::other)?,
            LockStatus::NoLock
        ),
        "exclusive owner",
    )?;
    boundaries(runtime, &client)?;
    let status = client.session().status();
    let mut ops = runtime.block_on(async {
        let mut ops = Vec::with_capacity(6);
        for _ in 0..6 {
            ops.push(open_op(&client).await?);
        }
        Ok::<_, io::Error>(ops)
    })?;
    phase(31, 0);
    // Each fixed-capacity trace is printed after the corresponding physical completion.
    for i in 1..=12 {
        let c = client.clone();
        let health = status.clone();
        let (returned_ops, row) = runtime.block_on(async {
            tokio::spawn(trial(c, health, ops, i))
                .await
                .map_err(io::Error::other)?
        })?;
        ops = returned_ops;

        println!("SG27 {row}");
    }
    let (slots, jobs, bytes) = status.peaks();
    event(c"peak_slots", slots as i64);
    event(c"peak_jobs", jobs as i64);
    event(c"peak_payload_bytes", bytes as i64);
    let start = now();
    let closed = client
        .session()
        .close()
        .ok_or_else(|| io::Error::other("missing drain"))?;
    check(
        ops.iter().all(|op| !op.handle().active()),
        "shutdown revocation",
    )?;
    runtime.block_on(closed).map_err(io::Error::other)??;
    event(c"drain_us", (now() - start).into());
    check(
        status.phase() == Phase::Closed && !status.uncertain(),
        "join",
    )?;
    let typed: Value = observer
        .load("circuit_timeouts")
        .map_err(io::Error::other)?
        .unwrap_or_default();
    check(
        typed["version"] == 1 && typed["histogram"].as_array().is_some_and(|h| !h.is_empty()),
        "typed timeout histogram",
    )?;
    event(c"nvs_set_calls", unsafe { state_set_calls() }.into());
    event(
        c"external_set_buffers",
        unsafe { state_external_sets() }.into(),
    );
    drop((client, ops));
    observer.acquire().map_err(io::Error::other)?;
    let mut join = [0; 3];
    unsafe { session_join_metrics(join.as_mut_ptr()) };
    println!("SG27 {}", json!({"event":"join","placement":join}));
    phase(32, 0);
    // Allow the upstream weak Guard periodic task to observe retirement.
    std::thread::sleep(Duration::from_millis(1100));
    Ok(())
}
