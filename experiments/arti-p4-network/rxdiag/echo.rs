use crate::stream::Provider;
use futures::{AsyncReadExt,AsyncWriteExt};
use std::net::{Ipv4Addr,SocketAddr};
use std::time::{Duration,Instant};
use tor_rtcompat::NetStreamProvider;

pub(crate) fn note(stage:u32,a:i32) {
    unsafe extern "C" { fn rx64_note(stage:u32,a:i32,b:i32); }
    unsafe { rx64_note(stage,a,0) };
}
pub(crate) fn native(n:i32) {
    unsafe extern "C" { fn rx64_native(n:i32); }
    unsafe { rx64_native(n) };
}
pub fn probe(endpoint:SocketAddr)->i32 {
    let provider=Provider::new(endpoint);
    let Ok(rt)=tokio::runtime::Builder::new_current_thread().enable_time().build() else { return 70 };
    let rc=rt.block_on(async {
        let Ok(Ok(mut socket))=tokio::time::timeout(Duration::from_secs(10),provider.connect(&endpoint,&())).await else { return 71 };
        let bound=Duration::from_secs(4);
        let start=Instant::now();
        let reply=tokio::time::timeout(bound,async {
            socket.write_all(b"P").await?;
            socket.flush().await?;
            let mut byte=[0];
            socket.read_exact(&mut byte).await?;
            Ok::<_,std::io::Error>(byte[0])
        }).await;
        match reply {
            Ok(Ok(b'P')) if start.elapsed()<=bound => 0,
            Ok(Ok(_)) => 73,
            _ => 72
        }
    });
    let end=Instant::now()+Duration::from_secs(10);
    while provider.active()>0 {
        if Instant::now()>=end { return 65 }
        std::thread::sleep(Duration::from_millis(5));
    }
    rc
}
#[unsafe(no_mangle)]
pub unsafe extern "C" fn rx64_rust_echo(p:*const u8)->i32 {
    let ep=unsafe {std::slice::from_raw_parts(p,6)};
    probe(SocketAddr::from((Ipv4Addr::new(ep[0],ep[1],ep[2],ep[3]),u16::from_be_bytes([ep[4],ep[5]]))))
}
