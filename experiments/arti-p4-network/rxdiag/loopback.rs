#![cfg(all(feature="rx-rust",not(target_os="espidf")))]
use std::{io::{Read,Write},net::TcpListener,sync::Mutex,thread,time::{Duration,Instant}};
static EVENTS:Mutex<Vec<(u32,i32)>>=Mutex::new(Vec::new());
#[unsafe(no_mangle)]
extern "C" fn rx64_note(stage:u32,a:i32,_b:i32){ EVENTS.lock().unwrap().push((stage,a)); }
#[unsafe(no_mangle)]
extern "C" fn rx64_native(n:i32){rx64_note(19,n,0);}

#[test]
fn one_connection_per_probe() {
    for (reply,delay,expected) in [(b'P',0,0),(b'Q',0,73),(b'P',4300,72)] {
        EVENTS.lock().unwrap().clear();
        let listener=TcpListener::bind(("127.0.0.1",0)).unwrap();
        let addr=listener.local_addr().unwrap();
        listener.set_nonblocking(true).unwrap();
        let server=thread::spawn(move || {
            let until=Instant::now()+Duration::from_secs(8);
            let mut socket=loop {
                match listener.accept() {
                    Ok((socket,_))=>break socket,
                    Err(e) if e.kind()==std::io::ErrorKind::WouldBlock && Instant::now()<until =>
                        thread::sleep(Duration::from_millis(5)),
                    Err(e)=>panic!("bounded loopback accept failed {e}")
                }
            };
            socket.set_nonblocking(false).unwrap();
            socket.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
            let mut b=[0];socket.read_exact(&mut b).unwrap();assert_eq!(b,[b'P']);
            thread::sleep(Duration::from_millis(delay));
            let result=socket.write_all(&[reply]);
            if delay==0 {result.unwrap();}
        });
        assert_eq!(p4_network::echo::probe(addr),expected);
        server.join().unwrap();
        let records=EVENTS.lock().unwrap();
        let delivered:Vec<_>=records.iter().filter(|(stage,n)| *n==1 && (19..=21).contains(stage)).copied().collect();
        if delay==0 {assert_eq!(delivered,[(19,1),(20,1),(21,1)]);}
        else {assert!(delivered.is_empty());}
    }
}
