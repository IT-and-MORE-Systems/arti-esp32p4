#![cfg(feature = "channel")]

#[test]
fn authenticated_loopback_channel() {
    let path = std::path::PathBuf::from(std::env::var_os("SG52_FIXTURE").unwrap());
    let record: [u8;58] = std::fs::read(path.join("peer.bin")).unwrap().try_into().unwrap();
    let ms = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_millis() as i64;
    let mut retirement = std::ptr::null_mut();
    assert_eq!(unsafe { p4_network::network_diagnostic(record.as_ptr(), ms, 0, &mut retirement) }, 0);
    assert_eq!(unsafe { p4_network::network_retire(&mut retirement, 12000) }, 0);
    assert!(retirement.is_null());
}
