//! Fresh-process semantic check at the real GuardMgr boundary.
use super::*;
use std::process::Command;
use tor_linkspec::HasRelayIds;
use tor_persist::{DurableStateMgr, StateMgr};
use tor_rtcompat::{ToplevelBlockOn, tokio::OfflineRuntime};

#[test]
fn guard_durable_restart() {
    let dir = tempfile::tempdir().unwrap();
    for mode in ["write", "read", "malformed"] {
        let status = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", "durable_restart::guard_child", "--nocapture"])
            .env("ARTI_STATE_TEST_DIR", dir.path())
            .env("ARTI_GUARD_TEST_PHASE", mode)
            .status()
            .unwrap();
        assert!(status.success());
        assert!(dir.path().join(mode).is_file());
    }
}

#[test]
fn guard_child() {
    let Ok(mode) = std::env::var("ARTI_GUARD_TEST_PHASE") else {
        return;
    };
    let dir = std::path::PathBuf::from(std::env::var_os("ARTI_STATE_TEST_DIR").unwrap());
    let rt = OfflineRuntime::create().unwrap();
    let state = if mode == "write" {
        assert!(DurableStateMgr::open_existing().is_err());
        DurableStateMgr::provision().unwrap()
    } else {
        DurableStateMgr::open_existing().unwrap()
    };
    state.acquire().unwrap();
    if mode == "malformed" {
        // Valid envelope and JSON, incompatible with the upstream GuardSets schema.
        let observer = DurableStateMgr::open_existing().unwrap();
        let handle = observer.create_handle::<u32>("observer");
        state.store("guards", &7).unwrap();
        assert!(matches!(
            GuardMgr::new(rt, state.clone(), &TestConfig::default()),
            Err(GuardMgrError::State(_))
        ));
        assert!(state.health().is_err());
        assert!(handle.load().is_err());
        drop(state);
        assert!(DurableStateMgr::open_existing().is_err());
        drop(handle);

        // A truncated backing file cannot be reopened as an empty namespace or reprovisioned.
        let path = dir.join("snapshot.bin");
        std::fs::OpenOptions::new()
            .write(true)
            .open(path)
            .unwrap()
            .set_len(10)
            .unwrap();
        assert!(DurableStateMgr::open_existing().is_err());
        assert!(DurableStateMgr::provision().is_err());
    } else {
        let (consensus, mds) = tor_netdir::testnet::construct_network().unwrap();
        use tor_netdir::{MdReceiver, PartialNetDir};
        // Default upstream parameters on the whole synthetic directory.
        let mut netdir = PartialNetDir::new(consensus, None);
        for md in mds {
            netdir.add_microdesc(md);
        }
        let netdir = netdir.unwrap_if_sufficient().unwrap();
        let mgr = GuardMgr::new(rt.clone(), state.clone(), &TestConfig::default()).unwrap();
        mgr.install_test_netdir(&netdir);
        let (id, mon, usable) = mgr.select_guard(GuardUsage::default()).unwrap();
        let ids = [
            id.ed_identity().unwrap().as_bytes(),
            id.rsa_identity().unwrap().as_bytes(),
        ]
        .concat();
        if mode == "write" {
            mon.succeeded();
            rt.block_on(async {
                assert!(usable.await.unwrap());
                mgr.flush_msg_queue().await;
            });
            let snapshot = dir.join("snapshot.bin");
            let empty_size = std::fs::metadata(&snapshot).unwrap().len();
            mgr.store_persistent_state().unwrap();
            let stored_size = std::fs::metadata(snapshot).unwrap().len();
            let mut guards = state.load::<serde_json::Value>("guards").unwrap().unwrap();
            // One record adds three size bytes and the original key to the empty envelope.
            let bytes = stored_size - empty_size - 3 - "guards".len() as u64;
            assert_eq!(bytes, serde_json::to_vec(&guards).unwrap().len() as u64);
            let sample = guards["default"]["guards"].as_array().unwrap().len();
            println!("Confirmed real Guard. Serialized bytes {bytes}, sample {sample}.");
            // Exercise flattened unknown fields at all three upstream levels.
            guards["future_set"] = serde_json::json!({"revision": 7});
            guards["default"]["future_sample"] = serde_json::json!("retained");
            guards["default"]["guards"][0]["future_guard"] = serde_json::json!(true);
            state.store("guards", &guards).unwrap();
            std::fs::write(dir.join("ids"), ids).unwrap();
            std::fs::write(dir.join("expected"), serde_json::to_vec(&guards).unwrap()).unwrap();
        } else {
            assert!(ids == std::fs::read(dir.join("ids")).unwrap());
            mgr.store_persistent_state().unwrap();
            let after = state.load::<serde_json::Value>("guards").unwrap().unwrap();
            let before: serde_json::Value =
                serde_json::from_slice(&std::fs::read(dir.join("expected")).unwrap()).unwrap();
            assert!(before == after);
        }
        assert_eq!(rt.denied_operations(), 0);
    }
    std::fs::write(dir.join(mode), b"pass").unwrap();
}
