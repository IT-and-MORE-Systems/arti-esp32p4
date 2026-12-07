#![cfg(all(windows, feature = "session-test"))]
//! The driver supplies a fresh private ARTI_STATE_TEST_DIR for this process.
use arti_client::TorClient;
use serde_json::json;
use std::{
    io,
    time::{Duration, Instant},
};
use tor_persist::{
    DurableStateMgr, StateMgr,
    gate_test_medium::arm,
    session::{Key, Operation, Phase},
};
use tor_rtcompat::{ToplevelBlockOn, tokio::OfflineRuntime};
const DEADLINE: Duration = Duration::from_millis(500);
fn seed() {
    let owner = DurableStateMgr::provision().unwrap();
    owner.acquire().unwrap();
    let id = json!({"ed25519":"AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA","rsa":"0000000000000000000000000000000000000000"});
    owner.store("guards",&json!({"default":{"guards":[{"id":id,"orports":["192.0.2.1:9001"],"confirmed_at":null,"unlisted_since":null,"added_at":"2026-01-01T00:00:00Z"}],"confirmed":[]},"lab_revision":0})).unwrap();
    owner.store("unrelated", &"kept").unwrap();
}
async fn active(client: &TorClient<OfflineRuntime>) -> Operation {
    client
        .session()
        .select(Default::default())
        .unwrap()
        .attempt(async { Ok(()) })
        .await
        .unwrap()
}
#[test]
fn client_session_lifetimes() {
    seed();
    let rt = OfflineRuntime::create_lab().unwrap();
    let c = TorClient::create_device_offline(rt.clone()).unwrap();
    let observer = DurableStateMgr::open_existing().unwrap();
    let health = c.session().status();
    let mut ops = rt.block_on(async {
        let mut ops = Vec::new();
        for _ in 0..8 {
            ops.push(active(&c).await)
        }
        ops
    });
    assert_eq!(health.peaks().0, 8);
    assert_eq!(
        c.session().select(Default::default()).err().unwrap().kind(),
        io::ErrorKind::WouldBlock
    );
    let stale = ops.pop().unwrap().handle();
    ops.push(rt.block_on(active(&c)));
    stale.cancel();
    assert!(ops.last().unwrap().handle().active());
    assert!(ops.last().unwrap().handle().generation() > stale.generation());
    for key in [Key::Guards, Key::Timeouts] {
        match key {
            Key::Guards => {
                c.session().advance_lab_revision().unwrap();
            }
            Key::Timeouts => c.session().note_completed(Duration::from_secs(3)).unwrap(),
        }
        let (entered, release) = arm("commit");
        let done = c.session().maintain(key).unwrap();
        entered.recv_timeout(Duration::from_secs(3)).unwrap();
        let queued = c.session().maintain(key).unwrap();
        let queued2 = c.session().maintain(key).unwrap();
        assert_eq!(
            c.session().maintain(key).unwrap_err().kind(),
            io::ErrorKind::WouldBlock
        );
        // An external watchdog releases I/O even when the negative control blocks Tokio.
        let (ack, rx) = std::sync::mpsc::channel();
        let watchdog = std::thread::spawn(move || {
            let punctual = rx.recv_timeout(DEADLINE).is_ok();
            release.send(true).unwrap();
            punctual
        });
        let mut victim = ops.pop().unwrap();
        let cancel = victim.handle();
        let h = health.clone();
        rt.block_on(async {
            tokio::spawn(async move {
                tokio::time::sleep(Duration::from_millis(5)).await;
                assert_eq!(h.phase(), Phase::Running);
                cancel.cancel();
                assert!(victim.run(std::future::ready(1)).await.is_err());
                let _ = ack.send(());
            })
            .await
            .unwrap()
        });
        assert!(
            watchdog.join().unwrap(),
            "maintenance blocked the Tokio heartbeat"
        );
        for completion in [done, queued, queued2] {
            rt.block_on(completion).unwrap().unwrap();
        }
        for sibling in &mut ops {
            let (tx, mut rx) = tokio::sync::mpsc::channel(1);
            tx.try_send(7).unwrap();
            assert_eq!(rt.block_on(sibling.run(rx.recv())).unwrap(), Some(7));
        }
        ops.push(rt.block_on(active(&c)));
    }
    assert_eq!(
        observer.load::<String>("unrelated").unwrap().unwrap(),
        "kept"
    );
    let timeout: serde_json::Value = observer.load("circuit_timeouts").unwrap().unwrap();
    assert_eq!(timeout["version"], 1);
    assert!(!timeout["histogram"].as_array().unwrap().is_empty());
    ops.truncate(4);
    // The second waiter shares a physically paused, previously unseen Guard snapshot.
    c.session().advance_lab_revision().unwrap();
    let (entered, release) = arm("set");
    let a = c.session().select(Default::default()).unwrap();
    entered.recv_timeout(DEADLINE).unwrap();
    let b = c.session().select(Default::default()).unwrap();
    assert_eq!(
        health.peaks().1,
        1,
        "identical checkpoint used another command"
    );
    // Fill both physical queue positions behind the paused shared checkpoint.
    c.session().advance_lab_revision().unwrap();
    let queued_a = c.session().select(Default::default()).unwrap();
    c.session().advance_lab_revision().unwrap();
    let queued_b = c.session().select(Default::default()).unwrap();
    c.session().advance_lab_revision().unwrap();
    assert_eq!(
        c.session().select(Default::default()).err().unwrap().kind(),
        io::ErrorKind::WouldBlock
    );
    assert_eq!(health.peaks().1, 3);
    drop(queued_a);
    a.handle().cancel();
    assert!(
        rt.block_on(a.attempt(async { panic!("cancelled attempt") }))
            .is_err()
    );
    release.send(true).unwrap();
    ops.push(rt.block_on(b.attempt(async { Ok(()) })).unwrap());
    drop(rt.block_on(queued_b.attempt(async { Ok(()) })).unwrap());
    let counts = rt.block_on(c.session().monitor_counts());
    // During the attempt; success has not yet been reported.
    let a = c.session().select(Default::default()).unwrap();
    let stop = a.handle();
    assert!(
        rt.block_on(a.attempt(async move {
            stop.cancel();
            Ok(())
        }))
        .is_err()
    );
    // A succeeded monitor precedes the independent usability decision.
    let a = c.session().select(Default::default()).unwrap();
    let stop = a.handle();
    let mut usability = rt.block_on(a.connect(async { Ok(()) })).unwrap();
    let ready = usability.hold();
    rt.block_on(async {
        let mut future = std::pin::pin!(usability.finish());
        std::future::poll_fn(|cx| {
            use std::future::Future;
            assert!(future.as_mut().poll(cx).is_pending());
            std::task::Poll::Ready(())
        })
        .await;
        // Both readiness and cancellation become observable before the next poll.
        ready();
        stop.cancel();
        assert!(future.await.is_err());
    });
    assert_eq!(
        rt.block_on(c.session().monitor_counts()),
        (counts.0 + 1, counts.1 + 1)
    );
    // Retire last client on the only Tokio worker while commit is physically held.
    c.session().advance_lab_revision().unwrap();
    let (entered, release) = arm("commit");
    let done = c.session().maintain(Key::Guards).unwrap();
    entered.recv_timeout(DEADLINE).unwrap();
    let start = Instant::now();
    rt.block_on(async { tokio::spawn(async move { drop(c) }).await.unwrap() });
    assert!(start.elapsed() < DEADLINE && ops.iter().all(|op| !op.handle().active()));
    assert_eq!(health.phase(), Phase::Closing);
    assert!(!observer.try_lock().unwrap().held());
    release.send(true).unwrap();
    rt.block_on(done).unwrap().unwrap();
    while health.phase() != Phase::Closed {
        assert!(start.elapsed() < Duration::from_secs(4));
        std::thread::yield_now();
    }
    drop(observer);
    let c = TorClient::create_device_offline(rt.clone()).unwrap();
    rt.block_on(c.session().maintain(Key::Timeouts).unwrap())
        .unwrap()
        .unwrap();
    assert_eq!(
        DurableStateMgr::open_existing()
            .unwrap()
            .load::<serde_json::Value>("circuit_timeouts")
            .unwrap(),
        Some(timeout)
    );
    let old = c.session().status();
    let active = rt.block_on(active(&c));
    c.session().advance_lab_revision().unwrap();
    let (entered, release) = arm("set");
    let pending = c.session().select(Default::default()).unwrap();
    entered.recv_timeout(DEADLINE).unwrap();
    let waiter = c.session().close().unwrap();
    drop(waiter);
    drop(c);
    release.send(false).unwrap();
    let start = Instant::now();
    while old.phase() != Phase::Closed {
        assert!(start.elapsed() < Duration::from_secs(4));
        std::thread::yield_now();
    }
    assert!(old.uncertain() && !active.handle().active() && !pending.handle().active());
    let fresh = TorClient::create_device_offline(rt.clone()).unwrap();
    assert_eq!(fresh.session().status().phase(), Phase::Running);
    let hot = rt.block_on(self::active(&fresh));
    let ready = fresh.session().select(Default::default()).unwrap();
    rt.block_on(fresh.session().maintain(Key::Guards).unwrap())
        .unwrap()
        .unwrap();
    fresh.session().advance_lab_revision().unwrap();
    let (entered, release) = arm("commit");
    let pending = fresh.session().select(Default::default()).unwrap();
    entered.recv_timeout(DEADLINE).unwrap();
    release.send(false).unwrap();
    assert!(
        rt.block_on(pending.attempt(async { panic!("uncertain pending") }))
            .is_err()
    );
    assert!(
        rt.block_on(ready.attempt(async { panic!("uncertain ready") }))
            .is_err()
    );
    assert!(!hot.handle().active() && fresh.session().status().uncertain());
    assert!(
        rt.block_on(fresh.session().close().unwrap())
            .unwrap()
            .is_err()
    );
    drop(fresh);
    let fresh = TorClient::create_device_offline(rt.clone()).unwrap();
    let surviving = rt.block_on(self::active(&fresh));
    let unconsumed = fresh.session().select(Default::default()).unwrap();
    // Complete the receipt before the normal aging pass, then hold replacement I/O.
    rt.block_on(fresh.session().maintain(Key::Guards).unwrap())
        .unwrap()
        .unwrap();
    rt.set_lab_elapsed(86400 * 365);
    let (entered, release) = arm("commit");
    let aged = fresh.session().maintain(Key::Guards).unwrap();
    entered.recv_timeout(DEADLINE).unwrap();
    assert!(
        rt.block_on(unconsumed.attempt(async { panic!("withdrawn Guard") }))
            .is_err()
    );
    assert!(surviving.handle().active());
    release.send(true).unwrap();
    rt.block_on(aged).unwrap().unwrap();
    assert!(fresh.session().select(Default::default()).is_err());
    // Let the real 60-second timer, without a trigger message, capture a changed Guard key.
    fresh.session().advance_lab_revision().unwrap();
    let (entered, release) = arm("commit");
    entered.recv_timeout(Duration::from_secs(65)).unwrap();
    let start = Instant::now();
    rt.block_on(async {
        tokio::spawn(async { tokio::time::sleep(Duration::from_millis(5)).await })
            .await
            .unwrap()
    });
    assert!(start.elapsed() < DEADLINE && surviving.handle().active());
    release.send(true).unwrap();
    rt.block_on(fresh.session().close().unwrap())
        .unwrap()
        .unwrap();
    assert!(!health.uncertain() && rt.denied_operations() == 0);
}
