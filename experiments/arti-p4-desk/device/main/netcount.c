/* #088 (LAB ONLY): what the board sends at the IP layer, counted in lwIP.
 *
 * Link-time wraps around the lwIP raw API, which every socket and every
 * internal client (DHCP, DNS) goes through:
 *   tcp_connect           every TCP connection; distinct targets are kept
 *                         (IPv4, port) for the check against the consensus,
 *   udp_send/_sendto/_if/_if_src
 *                         every UDP datagram; port 67 is DHCP, the rest is
 *                         counted as other UDP (D4 requires 0),
 *   dns_gethostbyname(_addrtype)
 *                         every DNS lookup (D4 requires 0).
 * DHCP messages are parsed: which fixed fields are set and which options are
 * present are printed by name and code. No value is printed (no address,
 * no MAC, no transaction id). */
#include <inttypes.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "lwip/dns.h"
#include "lwip/ip_addr.h"
#include "lwip/pbuf.h"
#include "lwip/tcp.h"
#include "lwip/udp.h"

extern unsigned resolver_denied(void);

static atomic_uint tcp_connects, udp_other, dhcp_msgs, dns_lookups, target_overflow, hostname_sent;
/* #096: TCP connects to a target Tor did not connect to (the status's leak counter). */
static atomic_uint not_tor;
extern bool sgtor_service_is_tor_target(uint32_t ip_be, uint16_t port);
static portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
#define TARGETS 64
static uint32_t target_ip[TARGETS];
static uint16_t target_port[TARGETS];
static unsigned targets;

static void note_target(const ip_addr_t *a, u16_t port)
{
    if (!a || !IP_IS_V4(a)) { atomic_fetch_add(&target_overflow, 1); return; }
    uint32_t ip = ip_2_ip4(a)->addr; /* network order */
    portENTER_CRITICAL(&lock);
    bool seen = false;
    for (unsigned i = 0; i < targets; i++)
        if (target_ip[i] == ip && target_port[i] == port) { seen = true; break; }
    if (!seen) {
        if (targets < TARGETS) { target_ip[targets] = ip; target_port[targets] = port; targets++; }
        else atomic_fetch_add(&target_overflow, 1);
    }
    portEXIT_CRITICAL(&lock);
}

/* DHCP: names of the fixed fields that are not zero and the codes of the
 * options present (RFC 2131/2132). */
static const char *const msg_names[] = {"?", "discover", "offer", "request", "decline", "ack", "nak", "release", "inform"};
static void inspect_dhcp(struct pbuf *p)
{
    static uint8_t m[576];
    u16_t n = pbuf_copy_partial(p, m, sizeof(m), 0);
    if (n < 240) { printf("SG88 {\"event\":\"dhcp\",\"short\":%u}\n", n); return; }
    static const struct { const char *name; uint16_t off, len; } fixed[] = {
        {"op", 0, 1}, {"htype", 1, 1}, {"hlen", 2, 1}, {"hops", 3, 1}, {"xid", 4, 4}, {"secs", 8, 2},
        {"flags", 10, 2}, {"ciaddr", 12, 4}, {"yiaddr", 16, 4}, {"siaddr", 20, 4}, {"giaddr", 24, 4},
        {"chaddr", 28, 16}, {"sname", 44, 64}, {"file", 108, 128}, {"cookie", 236, 4},
    };
    char fields[160] = "";
    for (unsigned i = 0; i < sizeof(fixed) / sizeof(fixed[0]); i++) {
        bool set = false;
        for (unsigned k = 0; k < fixed[i].len; k++) set |= m[fixed[i].off + k] != 0;
        if (set) {
            strlcat(fields, fields[0] ? ",\"" : "\"", sizeof(fields));
            strlcat(fields, fixed[i].name, sizeof(fields));
            strlcat(fields, "\"", sizeof(fields));
        }
    }
    char options[200] = "";
    unsigned type = 0;
    for (unsigned i = 240; i < n;) {
        uint8_t code = m[i];
        if (code == 0) { i++; continue; }      /* pad */
        if (code == 255) break;                 /* end */
        if (i + 1 >= n) break;
        uint8_t len = m[i + 1];
        if (code == 53 && len == 1 && i + 2 < n) type = m[i + 2];
        if (code == 12 || code == 81) atomic_fetch_add(&hostname_sent, 1);
        char c[8];
        snprintf(c, sizeof(c), "%s%u", options[0] ? "," : "", code);
        strlcat(options, c, sizeof(options));
        i += 2u + len;
    }
    printf("SG88 {\"event\":\"dhcp\",\"type\":\"%s\",\"len\":%u,\"fields_set\":[%s],\"options\":[%s]}\n",
           type < 9 ? msg_names[type] : "?", n, fields, options);
}

static void note_udp(struct pbuf *p, u16_t dst_port)
{
    if (dst_port == 67) {
        atomic_fetch_add(&dhcp_msgs, 1);
        inspect_dhcp(p);
    } else {
        atomic_fetch_add(&udp_other, 1);
        printf("SG88 {\"event\":\"udp_other\",\"port\":%u}\n", dst_port);
    }
}

extern err_t __real_tcp_connect(struct tcp_pcb *pcb, const ip_addr_t *ipaddr, u16_t port, tcp_connected_fn connected);
err_t __wrap_tcp_connect(struct tcp_pcb *pcb, const ip_addr_t *ipaddr, u16_t port, tcp_connected_fn connected)
{
    atomic_fetch_add(&tcp_connects, 1);
    note_target(ipaddr, port);
    if (!ipaddr || !IP_IS_V4(ipaddr) || !sgtor_service_is_tor_target(ip_2_ip4(ipaddr)->addr, port))
        atomic_fetch_add(&not_tor, 1);
    return __real_tcp_connect(pcb, ipaddr, port, connected);
}

extern err_t __real_udp_send(struct udp_pcb *pcb, struct pbuf *p);
err_t __wrap_udp_send(struct udp_pcb *pcb, struct pbuf *p)
{
    note_udp(p, pcb ? pcb->remote_port : 0);
    return __real_udp_send(pcb, p);
}
extern err_t __real_udp_sendto(struct udp_pcb *pcb, struct pbuf *p, const ip_addr_t *dst, u16_t port);
err_t __wrap_udp_sendto(struct udp_pcb *pcb, struct pbuf *p, const ip_addr_t *dst, u16_t port)
{
    note_udp(p, port);
    return __real_udp_sendto(pcb, p, dst, port);
}
extern err_t __real_udp_sendto_if(struct udp_pcb *pcb, struct pbuf *p, const ip_addr_t *dst, u16_t port, struct netif *netif);
err_t __wrap_udp_sendto_if(struct udp_pcb *pcb, struct pbuf *p, const ip_addr_t *dst, u16_t port, struct netif *netif)
{
    note_udp(p, port);
    return __real_udp_sendto_if(pcb, p, dst, port, netif);
}
extern err_t __real_udp_sendto_if_src(struct udp_pcb *pcb, struct pbuf *p, const ip_addr_t *dst, u16_t port,
                                      struct netif *netif, const ip_addr_t *src);
err_t __wrap_udp_sendto_if_src(struct udp_pcb *pcb, struct pbuf *p, const ip_addr_t *dst, u16_t port,
                               struct netif *netif, const ip_addr_t *src)
{
    note_udp(p, port);
    return __real_udp_sendto_if_src(pcb, p, dst, port, netif, src);
}

extern err_t __real_dns_gethostbyname(const char *name, ip_addr_t *addr, dns_found_callback found, void *arg);
err_t __wrap_dns_gethostbyname(const char *name, ip_addr_t *addr, dns_found_callback found, void *arg)
{
    (void)name; (void)addr; (void)found; (void)arg;
    atomic_fetch_add(&dns_lookups, 1);
    return ERR_ARG;     /* never resolve locally */
}
extern err_t __real_dns_gethostbyname_addrtype(const char *name, ip_addr_t *addr, dns_found_callback found, void *arg, u8_t type);
err_t __wrap_dns_gethostbyname_addrtype(const char *name, ip_addr_t *addr, dns_found_callback found, void *arg, u8_t type)
{
    (void)name; (void)addr; (void)found; (void)arg; (void)type;
    atomic_fetch_add(&dns_lookups, 1);
    return ERR_ARG;
}

/* #096, simplego_tor_status.h's leak counters: TCP connects not made by Tor,
 * DNS lookups tried, UDP datagrams other than DHCP. */
void netcount_leaks(uint32_t *tcp_not_tor, uint32_t *dns, uint32_t *udp)
{
    *tcp_not_tor = atomic_load(&not_tor);
    *dns = atomic_load(&dns_lookups);
    *udp = atomic_load(&udp_other);
}

/* For the Rust session: TCP connects, other UDP, DHCP messages, DNS lookups,
 * refused resolver calls (minus the two of the boot self-test), overflow. */
size_t netcount_totals(uint32_t *out, size_t n)
{
    if (n < 6) return 0;
    unsigned refused = resolver_denied();
    out[0] = atomic_load(&tcp_connects);
    out[1] = atomic_load(&udp_other);
    out[2] = atomic_load(&dhcp_msgs);
    out[3] = atomic_load(&dns_lookups);
    out[4] = refused >= 2 ? refused - 2 : 0;
    out[5] = atomic_load(&target_overflow);
    return 6;
}
size_t netcount_targets(uint32_t *ip, uint16_t *port, size_t n)
{
    portENTER_CRITICAL(&lock);
    size_t k = targets < n ? targets : n;
    memcpy(ip, target_ip, k * sizeof(*ip));
    memcpy(port, target_port, k * sizeof(*port));
    portEXIT_CRITICAL(&lock);
    return k;
}
void netcount_row(const char *tag)
{
    uint32_t t[6];
    netcount_totals(t, 6);
    printf("SG88 {\"event\":\"netcount\",\"tag\":\"%s\",\"tcp_connects\":%" PRIu32 ",\"udp_other\":%" PRIu32
           ",\"dhcp\":%" PRIu32 ",\"dns\":%" PRIu32 ",\"resolver_refused\":%" PRIu32 ",\"distinct_targets\":%u"
           ",\"hostname_sent\":%u,\"not_tor\":%u}\n", tag, t[0], t[1], t[2], t[3], t[4], targets, atomic_load(&hostname_sent),
           atomic_load(&not_tor));
}
