// Mode is selected at link time. The ordinary image always opens existing state.
unsafe extern "C" {
    fn state_writer_image() -> bool;
    fn state_set_calls() -> u32;
    fn state_external_sets() -> u32;
    fn state_stats(used: *mut usize, free: *mut usize) -> i32;
    fn state_nonce() -> u32;
}

fn restart(runtime: &OfflineRuntime) -> io::Result<()> {
    use std::time::Instant;
    let writer = unsafe { state_writer_image() };
    event(c"provision_mode", i64::from(writer));
    phase(30, 0);
    if writer {
        check(
            DurableStateMgr::open_existing().is_err(),
            "unexpected existing namespace",
        )?;
        drop(DurableStateMgr::provision().map_err(io::Error::other)?);
    }
    let mount = Instant::now();
    let observer = DurableStateMgr::open_existing().map_err(io::Error::other)?;
    event(c"mount_validate_us", mount.elapsed().as_micros() as i64);
    phase(34, 0);
    let start = Instant::now();
    let client = TorClient::create_device_offline(runtime.clone()).map_err(io::Error::other)?;
    event(c"constructor_us", start.elapsed().as_micros() as i64);
    let owner = client.lab_state();
    check(
        matches!(
            observer.try_lock().map_err(io::Error::other)?,
            LockStatus::NoLock
        ),
        "independent owner",
    )?;
    boundaries(runtime, &client)?;
    phase(31, 0);
    if writer {
        let nonce: [u32; 4] = std::array::from_fn(|_| unsafe { state_nonce() });
        let start = Instant::now();
        owner.store("guards", &nonce).map_err(io::Error::other)?;
        owner
            .store("circuit_timeouts", &nonce[2])
            .map_err(io::Error::other)?;
        event(c"small_stores_us", start.elapsed().as_micros() as i64);
        let start = Instant::now();
        for key in ["pad0", "pad1", "pad2", "pad3"] {
            owner
                .store(key, &"x".repeat(16340))
                .map_err(io::Error::other)?;
        }
        let mut worst = 0;
        for i in 0..12 {
            let at = Instant::now();
            let ch = if i % 2 == 0 { "y" } else { "x" };
            owner
                .store("pad0", &ch.repeat(16340))
                .map_err(io::Error::other)?;
            worst = worst.max(at.elapsed().as_micros());
        }
        event(c"near_limit_us", start.elapsed().as_micros() as i64);
        event(c"max_replacement_us", worst as i64);
        let before = unsafe { state_set_calls() };
        owner
            .store("pad0", &"x".repeat(16340))
            .map_err(io::Error::other)?;
        check(
            unsafe { state_set_calls() } == before,
            "unchanged overwrite",
        )?;
    }
    let read = Instant::now();
    let guards = owner
        .load::<[u32; 4]>("guards")
        .map_err(io::Error::other)?
        .ok_or_else(|| io::Error::other("missing guards"))?;
    let timeouts = owner
        .load::<u32>("circuit_timeouts")
        .map_err(io::Error::other)?;
    check(timeouts == Some(guards[2]), "inconsistent synthetic state")?;
    for key in ["pad0", "pad1", "pad2", "pad3"] {
        let v = owner
            .load::<String>(key)
            .map_err(io::Error::other)?
            .ok_or_else(|| io::Error::other("missing padding"))?;
        check(
            v.len() == 16340 && v.bytes().all(|b| b == b'x'),
            "near-limit readback",
        )?;
    }
    event(c"load_us", read.elapsed().as_micros() as i64);
    // Compare the random synthetic record between boots without logging its contents.
    let fingerprint = guards
        .iter()
        .flat_map(|x| x.to_le_bytes())
        .fold(2166136261u32, |h, b| {
            (h ^ u32::from(b)).wrapping_mul(16777619)
        });
    event(c"restart_fingerprint", i64::from(fingerprint));
    owner.health().map_err(io::Error::other)?;
    event(c"storage_healthy", 1);
    event(c"nvs_set_calls", i64::from(unsafe { state_set_calls() }));
    event(
        c"external_set_buffers",
        i64::from(unsafe { state_external_sets() }),
    );
    let (mut used, mut free) = (0, 0);
    check(
        unsafe { state_stats(&mut used, &mut free) } == 0,
        "NVS stats",
    )?;
    event(c"nvs_used_entries", used as i64);
    event(c"nvs_free_entries", free as i64);
    phase(32, 0);
    drop(client);
    observer.acquire().map_err(io::Error::other)?;
    Ok(())
}
