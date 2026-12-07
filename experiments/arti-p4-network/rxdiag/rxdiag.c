#include "rxdiag.h"
#include <stdatomic.h>
#include <string.h>
#include <stdio.h>
#ifdef RX64_TEST
extern int64_t esp_timer_get_time(void);
#else
#include "esp_timer.h"
#endif

/* Single shot. Writers reserve unique slots and release-publish complete rows.
 * Output never waits for a writer that was preempted at snapshot time. */
enum { CAPACITY=192 };
struct sample { atomic_uint ready; unsigned stage; int64_t us; int a,b; };
static struct sample samples[CAPACITY];
static atomic_uint issued, enabled, bound_port;
static uint32_t peer, station;
static unsigned port;
static int64_t origin;
static atomic_uint first_seq, seq_known;
static atomic_uint poll_count, max_gap;
static int64_t last_poll; /* one native reader, snapshot after it drains */

static unsigned be16(const uint8_t *p) { return ((unsigned)p[0]<<8) | p[1]; }
void rx64_arm(const uint8_t endpoint[6], uint32_t local_ip) {
    memcpy(&peer,endpoint,4);
    station=local_ip;
    port=be16(endpoint+4);
    origin=esp_timer_get_time();
    atomic_store(&enabled,1);
    rx64_note(RX_ARM,0,0);
}
void rx64_bind(uint32_t ip,unsigned remote,uint32_t local,unsigned ephemeral) {
    if (atomic_load(&enabled) && ip==peer && remote==port && local==station) {
        atomic_store(&bound_port,ephemeral);
        rx64_note(RX_BIND,0,0);
    }
}
bool rx64_tuple(const void *src,unsigned sport,const void *dst,unsigned dport) {
    if (!atomic_load(&enabled)) return false;
    unsigned local=atomic_load(&bound_port);
    return local && dport==local && sport==port && !memcmp(src,&peer,4) && !memcmp(dst,&station,4);
}
bool rx64_frame(const void *data,size_t len,unsigned stage,int *payload) {
    const uint8_t *p=data;
    if (!p || len<14 || !atomic_load(&enabled)) return false;
    unsigned type=be16(p+12), off=14;
    for (unsigned tags=0; tags<2 && (type==0x8100 || type==0x88a8); tags++) {
        if (len-off<4) return false;
        type=be16(p+off+2); off+=4;
    }
    if (type!=0x0800 || len-off<20) return false;
    p+=off; len-=off;
    unsigned ihl=(p[0]&15)*4, total=be16(p+2);
    if ((p[0]>>4)!=4 || ihl<20 || total>len || total<ihl+4 ||
        p[9]!=6 || (be16(p+6)&0x3fff)) return false;
    if (!rx64_tuple(p+12,be16(p+ihl),p+16,be16(p+ihl+2))) return false;
    {
        const uint8_t *tcp=p+ihl;
        unsigned available=total-ihl;
        int bytes=-1, relative=-1;
        if (available>=20) {
            unsigned header=(tcp[12]>>4)*4;
            if (header>=20 && header<=available) {
                bytes=(int)(available-header);
                uint32_t seq=((uint32_t)be16(tcp+4)<<16)|be16(tcp+6);
                if (stage==RX_SDIO_SEGMENT && (tcp[13]&0x12)==0x12 && !atomic_load(&seq_known)) {
                    atomic_store(&first_seq,seq);
                    atomic_store(&seq_known,1);
                }
                if (atomic_load(&seq_known)) relative=(int32_t)(seq-atomic_load(&first_seq));
            }
        }
        if (payload) *payload=bytes;
        if (stage) rx64_note(stage,bytes,relative);
    }
    return true;
}
void rx64_note(unsigned stage,int a,int b) {
    if (!atomic_load(&enabled)) return;
    unsigned i=atomic_fetch_add(&issued,1);
    if (i>=CAPACITY) return; /* includes the closed snapshot epoch */
    struct sample *s=&samples[i];
    s->us=esp_timer_get_time()-origin;
    s->stage=stage; s->a=a; s->b=b;
    atomic_store_explicit(&s->ready,1,memory_order_release);
}
void rx64_native(int n) {
    int64_t now=esp_timer_get_time();
    if (last_poll && now-last_poll>max_gap) max_gap=(unsigned)(now-last_poll);
    last_poll=now;
    if (n==-1) {
        if (++poll_count==1) rx64_note(RX_NATIVE,-1,0);
    } else rx64_note(RX_NATIVE,n,0);
}
void rx64_dump(void) {
    rx64_note(RX_POLL,poll_count,max_gap);
    atomic_store(&enabled,0);
    unsigned count=atomic_fetch_or(&issued,1u<<31), printed=0;
    for (unsigned i=0;i<count && i<CAPACITY;i++) {
        struct sample *s=&samples[i];
        if (!atomic_load_explicit(&s->ready,memory_order_acquire)) continue;
        printf("SG64 %u %u %lld %d %d\n",i,s->stage,(long long)s->us,s->a,s->b);
        printed++;
    }
    printf("SG64 END %u %u\n",printed,count-printed);
}
