/* Linked only by the linger stress profile. Only the held socket changes policy. */
#include <stdatomic.h>
#include <errno.h>
#include <unistd.h>
#include <fcntl.h>
#include "lwip/sockets.h"
#include "lwip/sys.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
extern void lab_event(const char *, int64_t);
static _Thread_local int closing;
static atomic_uint local_port;
static atomic_int in_sem, pending;
static int64_t wait_enter_us, wait_exit_us, exit_us;

/* Called on the TCP/IP thread exactly where positive linger defers completion. */
void sg58_linger_pending(unsigned port)
{
    if (port == atomic_load(&local_port)) atomic_store(&pending, 1);
}
u32_t __real_sys_arch_sem_wait(sys_sem_t *, u32_t);
u32_t __wrap_sys_arch_sem_wait(sys_sem_t *sem, u32_t timeout)
{
    if (closing && timeout == 0) {
        wait_enter_us = esp_timer_get_time();
        atomic_store(&in_sem, 1);
    }
    u32_t result = __real_sys_arch_sem_wait(sem, timeout);
    if (closing && timeout == 0) {
        wait_exit_us = esp_timer_get_time();
        atomic_store(&in_sem, 0);
    }
    return result;
}
int sg58_waiting(void) { return atomic_load(&pending) && atomic_load(&in_sem); }
int64_t sg58_exit_us(void) { return exit_us; }
int sg58_close(int fd)
{
    struct sockaddr_in local;
    socklen_t len = sizeof(local);
    struct linger policy = {1, 3};
    static const char block[1024] = {0};
    unsigned bytes = 0;
    int rc = -1;
    if (getsockname(fd, (struct sockaddr *)&local, &len) ||
        setsockopt(fd, SOL_SOCKET, SO_LINGER, &policy, sizeof(policy))) goto done;
    atomic_store(&local_port, ntohs(local.sin_port));
    int64_t until = esp_timer_get_time() + 250000;
    while (bytes < 98304 && esp_timer_get_time() < until) {
        ssize_t n = send(fd, block, sizeof(block), 0);
        if (n > 0) bytes += n;
        else if (n < 0 && (errno == EWOULDBLOCK || errno == EAGAIN)) vTaskDelay(1);
        else break;
    }
    int flags = fcntl(fd, F_GETFL, 0);
    if (!bytes || flags < 0 || fcntl(fd, F_SETFL, flags & ~O_NONBLOCK)) goto done;
    rc = 0;
done:
    closing = 1;
    int closed = close(fd);
    exit_us = esp_timer_get_time();
    closing = 0;
    lab_event("stress_wait_enter", wait_enter_us);
    lab_event("stress_wait_exit", wait_exit_us);
    lab_event("stress_native_bytes", bytes);
    lab_event("stress_native_deferred", atomic_load(&pending));
    lab_event("stress_close_rc", closed);
    return rc || closed;
}
