"""Apply the receive observer only to a fresh prepared #052 workspace."""
import argparse
import hashlib
from pathlib import Path

HERE=Path(__file__).resolve().parent
PINS={
    "tcp.c":"982acb23f0c13de6b586e165b89439319bab9776e07cc0eaee970c753e853fe1",
    "tcp_in.c":"763b45ee530d10e3b3f8f897601c97fd54a5d386484aec2984b77929c8d51cc4",
    "wlanif.c":"0e02a9c328e5a4b08d89793b0a11a878fc02be9de007592f0e95ee2048d8f714",
    "eh_host_bus_sdio.c":"405d16adce1c4b2ae5d4a151aed10fa0a8a797bdaf75b6d3921a98304030bb7f",
}

def pinned(path):
    if hashlib.sha256(path.read_bytes()).hexdigest()!=PINS[path.name]:
        raise ValueError("unexpected upstream source "+path.name)
    return '#include "rxdiag.h"\n'+path.read_text()

def sub(source,old,new):
    if source.count(old)!=1:
        raise ValueError("unexpected anchor: "+old)
    return source.replace(old,new)

def staging(source):
    # The observer may inspect the inner frame only when it fits in this
    # aggregate. Failed validation and failed whole reads have no flow identity.
    oom = """if (!pkt_rxbuff) {
            int bytes=-1;
            bool matched=(uint32_t)offset+len<=buf_len &&
                ((struct esp_payload_header *)buf)->if_type==ESP_STA_IF &&
                rx64_frame(buf+offset,len,RX_SDIO_SEGMENT,&bytes);
            rx64_note(RX_SDIO_STAGING,matched?7:3,matched?bytes:0);
"""
    for begin,end in (("static esp_err_t sdio_push_aggr_to_queue(", "static uint8_t * sdio_rx_get_buffer("),
                      ("static esp_err_t sdio_streaming_push_data_to_queue(", "static esp_err_t sdio_rx_push_data_to_queue(")):
        start=source.index(begin)
        stop=source.index(end,start)
        source=source[:start]+sub(source[start:stop],"if (!pkt_rxbuff) {",oom)+source[stop:]
    for marker,reason in (('ESP_LOGW(TAG, "rx_get_buffer(',4),('ESP_LOGE(TAG, "%s: Failed to read data',5),
                          ('ESP_LOGE(TAG, "stream-rx size overrun',6),('ESP_LOGE(TAG, "aggr rx: sub-frame size',6)):
        source=sub(source,marker,f"rx64_note(RX_SDIO_STAGING,{reason},0);\n            "+marker)
    return sub(source,'ESP_LOG_BUFFER_HEX_LEVEL(TAG, buf, (buf_len < 32) ? buf_len : 32, ESP_LOG_ERROR);',
               '/* Dedicated receive profile records only the bounded drop category. */')

def copy_text(source,dest):
    dest.write_bytes(source.read_text(encoding="utf-8").encode("utf-8"))

def configure(lab,idf):
    lab,idf=lab.resolve(),idf.resolve()
    if lab==idf or idf in lab.parents or lab in idf.parents:
        raise ValueError("use an isolated prepared workspace outside the SDK")
    base={
        "p4-image/main/network.c":"a215dedda49826e55a4ae70adfb58500c9d413dc6f18b82958643572ec03c7df",
        "p4-network/src/lib.rs":"aa9faf0d1c4eb4a1cdb77a71d06380dcd6b36210a2e13cbca22e43edc1520c39",
        "p4-network/src/stream.rs":"63843bcc17eadd1806d3af581062cd46bf9a1246e4eaa520d7f52534042cf184",
        "p4-network/Cargo.toml":"9dd49e22a1d876003dbd14c65c14ff6304676f855fdbce520efc165f8d8ed0c6",
        "p4-image/CMakeLists.txt":"bb55b23d364dedb699b8e0ebd51fabb103d4060bc953cf0eb755db2944c074fb",
        "p4-image/main/CMakeLists.txt":"fe1aaf48ba70d4629a74eaf0dcfb623ec305630f95882a5ed85d546fc66b4380",
    }
    for name,pin in base.items():
        if hashlib.sha256((lab/name).read_text().encode()).hexdigest()!=pin:
            raise ValueError("unexpected prepared overlay "+name)
    image=lab/"p4-image"
    main=image/"main"
    dst=main/"rx64"
    dst.mkdir()
    for name in ("rxdiag.h","rxdiag.c","echo.c","ps_control.c","profile.cmake"):
        copy_text(HERE/name,dst/name)
    tcp=idf/"components/lwip/lwip/src/core"
    s=pinned(tcp/"tcp.c")
    s=sub(s,"  ret = tcp_enqueue_flags(pcb, TCP_SYN);",'''  if (IP_IS_V4(&pcb->remote_ip) && IP_IS_V4(&pcb->local_ip))
    rx64_bind(ip4_addr_get_u32(ip_2_ip4(&pcb->remote_ip)), pcb->remote_port,
              ip4_addr_get_u32(ip_2_ip4(&pcb->local_ip)), pcb->local_port);
  ret = tcp_enqueue_flags(pcb, TCP_SYN);''')
    (dst/"tcp.c").write_text(s)
    s=pinned(tcp/"tcp_in.c")
    s=sub(s,"static err_t tcp_process(",'''/* Owned by the lwIP core, just like inseg/recv_data. */
static bool rx64_flow;
static uint32_t rx64_first_data;
static bool rx64_seq_known;
static err_t tcp_process(''')
    s=sub(s,"  tcphdr = (struct tcp_hdr *)p->payload;",'''  uint16_t ports[2];
  rx64_flow = IP_IS_V4(ip_current_src_addr()) && IP_IS_V4(ip_current_dest_addr()) &&
    pbuf_copy_partial(p, ports, sizeof ports, 0) == sizeof ports &&
    rx64_tuple(ip_2_ip4(ip_current_src_addr()), lwip_ntohs(ports[0]),
               ip_2_ip4(ip_current_dest_addr()), lwip_ntohs(ports[1]));
  int rxbytes=-1; bool rxchecked=false;
  if (rx64_flow) {
    unsigned hdr=p->len>=TCP_HLEN ? (pbuf_get_at(p,12)>>4)*4 : 0;
    if (hdr>=TCP_HLEN && hdr<=p->tot_len) rxbytes=p->tot_len-hdr;
    rx64_note(RX_TCP_HEADER,p->tot_len,rxbytes);
  }
  tcphdr = (struct tcp_hdr *)p->payload;''')
    s=sub(s,"    if (chksum != 0) {","    if (rx64_flow) { rxchecked=true; rx64_note(RX_TCP_CHECKSUM,chksum==0,rxbytes); }\n    if (chksum != 0) {")
    s=s.replace("TCP_STATS_INC(tcp.lenerr);","if (rx64_flow) rx64_note(RX_TCP_LENGTH,-1,0);\n    TCP_STATS_INC(tcp.lenerr);")
    s=sub(s,"  /* sanity-check header length */","  if (rx64_flow && !rxchecked) rx64_note(RX_TCP_CHECKSUM,2,rxbytes);\n  /* sanity-check header length */")
    s=sub(s,"  tcphdr_optlen = (u16_t)(hdrlen_bytes - TCP_HLEN);","  if (rx64_flow) rx64_note(RX_TCP_LENGTH,hdrlen_bytes,p->tot_len-hdrlen_bytes);\n  tcphdr_optlen = (u16_t)(hdrlen_bytes - TCP_HLEN);")
    s=sub(s,"    /* The incoming segment belongs to a connection. */","    if (rx64_flow) rx64_note(RX_PCB,pcb->state,rxbytes);\n    /* The incoming segment belongs to a connection. */")
    s=sub(s,"    LWIP_DEBUGF(TCP_RST_DEBUG, (\"tcp_input: no PCB", "    if (rx64_flow) rx64_note(RX_PCB,-1,0);\n    LWIP_DEBUGF(TCP_RST_DEBUG, (\"tcp_input: no PCB")
    s=sub(s,"        pcb->rcv_nxt = seqno + 1;",'''        pcb->rcv_nxt = seqno + 1;
        if (rx64_flow) { rx64_first_data=pcb->rcv_nxt; rx64_seq_known=true; }''')
    s=sub(s,"        pcb->rcv_nxt = seqno + tcplen;",'''        pcb->rcv_nxt = seqno + tcplen;
        if (rx64_flow) {
          rx64_note(RX_WINDOW,1,pcb->rcv_wnd);
          rx64_note(RX_ACCEPT,inseg.len,rx64_seq_known?(int)(pcb->rcv_nxt-rx64_first_data):-1);
        }''')
    s=sub(s,"          pcb->rcv_nxt += TCP_TCPLEN(cseg);",'''          pcb->rcv_nxt += TCP_TCPLEN(cseg);
          if (rx64_flow) rx64_note(RX_ACCEPT,cseg->len,rx64_seq_known?(int)(pcb->rcv_nxt-rx64_first_data):-1);''')
    for needle,code in (("/* The incoming segment is not within the window. */",-1),
                        ("/* We get here if the incoming segment is out-of-sequence. */",0)):
        s=sub(s,needle,needle+f"\n        if (rx64_flow) rx64_note(RX_WINDOW,{code},pcb->rcv_wnd);")
    (dst/"tcp_in.c").write_text(s)
    wlan=idf/"components/esp_netif/lwip/netif/wlanif.c"
    s=pinned(wlan)
    s=sub(s,"    if(unlikely(!buffer",'''    int payload=-1; bool observed=rx64_frame(buffer,len,RX_NETIF_SEGMENT,&payload);
    if (observed) rx64_note(RX_NETIF,netif_is_up(netif)!=0,payload);
    if(unlikely(!buffer''')
    a=s.index("bool observed=")
    s=s[:a]+s[a:].replace("    if (p == NULL) {","    if (observed) rx64_note(RX_PBUF,p!=NULL,payload);\n    if (p == NULL) {")
    s=sub(s,"    if (unlikely(netif->input(p, netif) != ERR_OK)) {",'''    err_t input_rc=netif->input(p,netif);
    if (observed) rx64_note(RX_INPUT,input_rc,payload);
    if (unlikely(input_rc != ERR_OK)) {''')
    (dst/wlan.name).write_text(s)
    bus=next((image/"managed_components").rglob("eh_host_bus_sdio.c"))
    s=pinned(bus)
    s=sub(s,"if (checksum != rx_checksum) {","if (checksum != rx_checksum) {\n            rx64_note(RX_SDIO_CHECKSUM,1,0);")
    s=sub(s,"if (len) {\n\t\t\tESP_LOGE", "rx64_note(RX_SDIO_INVALID,1,0);\n        if (len) {\n\t\t\tESP_LOGE")
    s=s.replace("sdio_rx_stream_drops++;","rx64_note(RX_SDIO_STAGING,1,0);\n            sdio_rx_stream_drops++;")
    slot_log = ('ESP_LOGE(TAG, "Rx slot busy, dropped #%lu (drain stalled)",\n'
                '\t\t\t\t         (unsigned long)(++sdio_rx_slot_drops));')
    s=sub(s, 'if (s_running)\n\t\t\t\t' + slot_log,
          'if (s_running) {\n\t\t\t\trx64_note(RX_SDIO_STAGING,2,0);\n\t\t\t\t'
          + slot_log + '\n\t\t\t}')
    s=sub(s,"if( (!from_slave_queue",'''int payload=-1; bool observed=buf_handle.if_type==ESP_STA_IF && rx64_frame(buf_handle.payload,len,RX_SDIO_SEGMENT,&payload);
    if (observed) {
        rx64_note(RX_SDIO_FRAME,len,0);
        rx64_note(RX_CHECK_MODE,eh_frame_checksum_enabled(),payload);
    }
    if( (!from_slave_queue''')
    s=sub(s,'ESP_LOGI(TAG, "uninitialised from_slave_queue','if (observed) rx64_note(RX_SDIO_QUEUE,-1,payload);\n        ESP_LOGI(TAG, "uninitialised from_slave_queue')
    s=sub(s,"eh_host_port_queue_send(from_slave_queue[pkt_prio], &buf_handle, EH_HOST_PORT_WAIT_FOREVER);",'''int queue_rc=eh_host_port_queue_send(from_slave_queue[pkt_prio], &buf_handle, EH_HOST_PORT_WAIT_FOREVER);
    if (observed) rx64_note(RX_SDIO_QUEUE,queue_rc,payload);''')
    s=sub(s,"if (chan_arr[buf_handle->if_type] &&",'''int payload=-1; bool observed = buf_handle->if_type==ESP_STA_IF && rx64_frame(buf_handle->payload,buf_handle->payload_len,0,&payload);
                if (chan_arr[buf_handle->if_type] &&''')
    s=sub(s,"if (!copy_payload) {","if (!copy_payload) {\n                        if (observed) rx64_note(RX_SDIO_COPY_FAIL,1,0);")
    s=sub(s,"/* Older wifi-remote", "if (observed) rx64_note(RX_CALLBACK,ret,payload);\n                /* Older wifi-remote")
    s=sub(s,'ESP_LOGW(TAG, "rx-drop: no channel','if (observed) rx64_note(RX_SDIO_NOCB,1,0);\n                ESP_LOGW(TAG, "rx-drop: no channel')
    (dst/bus.name).write_text(staging(s))
    with (image/"CMakeLists.txt").open("a") as out:
        out.write('\ninclude("${CMAKE_CURRENT_SOURCE_DIR}/main/rx64/profile.cmake")\n')
    with (main/"CMakeLists.txt").open("a") as out:
        out.write('''
if(SG64_PROFILE MATCHES "^(rx-c|rx-rust|ps-min|ps-none)$")
    target_sources(${COMPONENT_LIB} PRIVATE rx64/rxdiag.c)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE SG64_DIAG=1)
    if(NOT SG64_PROFILE STREQUAL "rx-rust")
        target_sources(${COMPONENT_LIB} PRIVATE rx64/echo.c)
        target_compile_definitions(${COMPONENT_LIB} PRIVATE SG64_C=1)
    endif()
    if(SG64_PROFILE MATCHES "^ps-(min|none)$")
        if(SG64_PROFILE STREQUAL "ps-min")
            set(ps_mode WIFI_PS_MIN_MODEM)
        else()
            set(ps_mode WIFI_PS_NONE)
        endif()
        target_sources(${COMPONENT_LIB} PRIVATE rx64/ps_control.c)
        target_compile_definitions(${COMPONENT_LIB} PRIVATE SG68_MODE=${ps_mode})
    endif()
endif()
''')
    p=main/"network.c"
    s=sub(p.read_text(),"    int64_t ms;",'''#ifdef SG64_DIAG
    extern void rx64_arm(const uint8_t *,uint32_t);
    extern void rx64_dump(void);
    extern void rx64_note(unsigned,int,int);
    esp_netif_ip_info_t ips;
    if (input[168] || esp_netif_get_ip_info(netif,&ips)!=ESP_OK) { rc=74; goto cleanup; }
#ifdef SG68_MODE
    extern int rx68_compare(const uint8_t *,uint32_t);
    rc=rx68_compare(input+102,ips.ip.addr);
    if (rc==65 || rc==77) goto retain_network;
#else
    wifi_ps_type_t ps;
    esp_err_t ps_rc=eh_host_wifi_get_ps(&ps);
    lab_event("rx_ps_known",ps_rc==ESP_OK);
    if (ps_rc==ESP_OK) { lab_event("rx_ps_rc",ps_rc); lab_event("rx_ps_mode",ps); }
    rx64_arm(input+102,ips.ip.addr);
#ifdef SG64_C
    extern int rx64_c_echo(const uint8_t *);
    rc=rx64_c_echo(input+102);
#else
    extern int rx64_rust_echo(const uint8_t *);
    rc=rx64_rust_echo(input+102);
#endif
    rx64_note(22,rc,0);
    rx64_dump();
    if (rc==65) goto retain_network;
#endif
#else
    int64_t ms;''')
    p.write_text(sub(s,"\ncleanup:", "\n#endif\ncleanup:"))
    rust=lab/"p4-network"
    with (rust/"Cargo.toml").open("r+") as out:
        s=out.read();out.seek(0);out.write(sub(s,"[features]","[features]\nrx-rust = []"))
    copy_text(HERE/"echo.rs",rust/"src/echo.rs")
    copy_text(HERE/"loopback.rs",rust/"tests/rx64_loopback.rs")
    with (rust/"src/lib.rs").open("a") as out:out.write('\n#[cfg(feature="rx-rust")]\npub mod echo;\n')
    p=rust/"src/stream.rs"
    s=sub(p.read_text(),"return Poll::Ready(s.rx.read(out));",'''let res=s.rx.read(out);
            #[cfg(feature="rx-rust")] if let Ok(n)=res { crate::echo::note(21,n as i32); }
            return Poll::Ready(res);''')
    s=sub(s,"            match socket.read(&mut scratch[..room]) {",'''            let received=socket.read(&mut scratch[..room]);
            #[cfg(feature="rx-rust")]
            crate::echo::native(match &received { Ok(n)=>*n as i32, Err(e) if e.kind()==ErrorKind::WouldBlock=>-1, Err(_)=>-2 });
            match received {''')
    s=sub(s,"s.rx.extend(&scratch[..n]);",'s.rx.extend(&scratch[..n]);\n                    #[cfg(feature="rx-rust")] crate::echo::note(20,n as i32);')
    p.write_text(s)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("lab",type=Path);p.add_argument("idf",type=Path)
    a=p.parse_args();configure(a.lab,a.idf)
