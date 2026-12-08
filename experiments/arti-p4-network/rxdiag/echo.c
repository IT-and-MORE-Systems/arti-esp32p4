#include "rxdiag.h"
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#include <limits.h>
#include <fcntl.h>
#include <string.h>
#include <unistd.h>
#ifdef RX64_TEST
#include <arpa/inet.h>
#include <sys/select.h>
#include <sys/socket.h>
#include <time.h>
extern int64_t esp_timer_get_time(void);
static void poll_delay(void) { struct timespec ts={0,5000000}; nanosleep(&ts,NULL); }
#else
#include "lwip/sockets.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
static void poll_delay(void) { vTaskDelay(pdMS_TO_TICKS(5) ? pdMS_TO_TICKS(5) : 1); }
#endif

#ifdef SG68_MODE
/* Single fresh boot. Retain the exchange outcome even if close stalls. */
static atomic_int exchange_before_close = -1;
int rx68_exchange_snapshot(void) {
    return atomic_load_explicit(&exchange_before_close, memory_order_acquire);
}
#endif

/* One descriptor, one preparation byte, one deadline for send + reply. */
static int socket_exchange(const uint8_t ep[6]) {
    struct sockaddr_in addr = {.sin_family=AF_INET};
    memcpy(&addr.sin_addr,ep,4);
    memcpy(&addr.sin_port,ep+4,2);
    int fd=socket(AF_INET,SOCK_STREAM,IPPROTO_TCP);
    if (fd<0) return 70;
    int rc=71, flags=fcntl(fd,F_GETFL,0);
    if (flags<0 || fcntl(fd,F_SETFL,flags|O_NONBLOCK)<0) goto done;
    if (connect(fd,(struct sockaddr *)&addr,sizeof(addr))<0) {
        if (errno!=EINPROGRESS) goto done;
        fd_set writes;
        FD_ZERO(&writes); FD_SET(fd,&writes);
        struct timeval timeout={8,0};
        if (select(fd+1,NULL,&writes,NULL,&timeout)!=1) goto done;
        int error=0; socklen_t len=sizeof(error);
        if (getsockopt(fd,SOL_SOCKET,SO_ERROR,&error,&len)<0 || error) goto done;
    }
    int64_t end=esp_timer_get_time()+4000000;
    bool sent=false;
    rc=72;
    while (esp_timer_get_time()<end) {
        unsigned char byte='P';
        if (!sent) {
            int n=send(fd,&byte,1,0);
            if (n==1) sent=true;
            else if (n>=0 || (errno!=EWOULDBLOCK && errno!=EAGAIN)) break;
        }
        if (sent) {
            int n=recv(fd,&byte,1,0);
            int kind=n>=0?n:(errno==EWOULDBLOCK || errno==EAGAIN?-1:-2);
            rx64_native(kind);
            if (kind==1) {
                rx64_note(RX_CONSUME,1,0);
                rc=(byte=='P' && esp_timer_get_time()<=end)?0:73;
                break;
            }
            if (kind!=-1) break;
        }
        poll_delay();
    }
done:
#ifdef SG68_MODE
    atomic_store_explicit(&exchange_before_close, rc, memory_order_release);
#endif
    close(fd);
    return rc;
}


/* Same requested worker stack and inherited P4 pthread configuration as
 * Provider. The static context survives quarantine if native close stalls. */
static uint8_t destination[6];
static atomic_int outcome;
static void *worker(void *unused) {
    (void)unused;
    int rc=socket_exchange(destination);
    atomic_store_explicit(&outcome,rc,memory_order_release);
    return NULL;
}
int rx64_c_echo(const uint8_t ep[6]) {
    memcpy(destination,ep,6);
    atomic_store(&outcome,-1);
    pthread_attr_t attr;
    if (pthread_attr_init(&attr)) return 70;
    size_t stack=12*1024;
#ifdef RX64_TEST
    if (stack<PTHREAD_STACK_MIN) stack=PTHREAD_STACK_MIN;
#endif
    pthread_t thread;
    int err=pthread_attr_setstacksize(&attr,stack);
    if (!err) err=pthread_attr_setdetachstate(&attr,PTHREAD_CREATE_DETACHED);
    if (!err) err=pthread_create(&thread,&attr,worker,NULL);
    pthread_attr_destroy(&attr);
    if (err) return 70;
    int64_t end=esp_timer_get_time()+24000000;
    for (;;) {
        int rc=atomic_load_explicit(&outcome,memory_order_acquire);
        if (rc>=0) return rc;
        if (esp_timer_get_time()>=end) return 65;
        poll_delay();
    }
}
