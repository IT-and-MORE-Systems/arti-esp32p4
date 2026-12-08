#include "rxdiag.h"
#include <assert.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <arpa/inet.h>

int64_t esp_timer_get_time(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC,&t);
    return (int64_t)t.tv_sec*1000000+t.tv_nsec/1000;
}
extern int rx64_c_echo(const uint8_t *);
int main(int argc,char **argv) {
    uint8_t ep[]={127,0,0,1,0,1}, self[]={127,0,0,2};
    uint32_t ip,local;
    memcpy(&ip,ep,4); memcpy(&local,self,4);
    if (argc==2) {
        unsigned port=strtoul(argv[1],NULL,10);
        ep[4]=port>>8; ep[5]=port;
        rx64_arm(ep,local);
        int rc=rx64_c_echo(ep);
#ifdef SG68_MODE
        extern int rx68_exchange_snapshot(void);
        assert(rx68_exchange_snapshot()==rc);
#endif
        rx64_dump();
        return rc;
    }
    uint8_t frame[55]={0};
    frame[12]=8; frame[14]=0x45; frame[17]=41; frame[23]=6;
    memcpy(frame+26,ep,4); memcpy(frame+30,self,4);
    frame[35]=1; frame[37]=2; frame[46]=0x50;
    rx64_arm(ep,local);
    assert(!rx64_frame(frame,sizeof frame,26,NULL));
    rx64_bind(ip,1,local,2);
    for (unsigned i=0;i<sizeof frame;i++) assert(!rx64_frame(frame,i,26,NULL));
    assert(rx64_frame(frame,sizeof frame,26,NULL));
    uint8_t tagged[59];
    memcpy(tagged,frame,12);tagged[12]=0x81;tagged[13]=0;tagged[14]=tagged[15]=0;
    memcpy(tagged+16,frame+12,sizeof frame-12);
    assert(rx64_frame(tagged,sizeof tagged,26,NULL));
    assert(!rx64_frame(tagged,16,26,NULL));
    assert(!rx64_frame(NULL,sizeof frame,26,NULL));
    frame[37]=3;assert(!rx64_frame(frame,sizeof frame,26,NULL));frame[37]=2;
    frame[26]^=1;assert(!rx64_frame(frame,sizeof frame,26,NULL));frame[26]^=1;
    frame[20]=0x20;assert(!rx64_frame(frame,sizeof frame,26,NULL));frame[20]=0;
    frame[14]=0x4f;assert(!rx64_frame(frame,sizeof frame,26,NULL));frame[14]=0x45;
    frame[46]=0xf0;assert(rx64_frame(frame,sizeof frame,26,NULL)); /* tuple known, length invalid */
    for (unsigned i=0;i<200;i++) rx64_note(RX_TCP_LENGTH,-1,0);
    rx64_dump();
    return 0;
}
