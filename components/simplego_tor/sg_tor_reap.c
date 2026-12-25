/**
 * sg_tor_reap.c - Tor's ended threads are freed by a running task, never by
 * FreeRTOS's idle task (#169)
 *
 * ESP-IDF 6.1.1 (pthread.c, tasks.c): a detached thread ends with
 * vTaskDelete(NULL). A task cannot free its own stack, so its stack and control
 * block wait for the idle task (prvCheckTasksWaitingTermination). The same
 * happens to a joined thread that still runs on the other core when the joiner
 * calls vTaskDelete(handle). Under load the idle task gets no time for seconds
 * and Tor's stacks stayed in the region that long (#168: 5.9 s).
 * vTaskDelete(handle) of a task that runs on no core frees it at once, in the
 * caller.
 *
 * The component links with --wrap for pthread_create, pthread_join and
 * pthread_detach. For Tor's threads (the next thread's name was given by
 * sgtor_thread_next, or the creator is one of Tor's threads and the name is
 * inherited):
 *  - create: a record of the thread in the device's own heap (never the region);
 *  - detach: only noted here. For ESP-IDF the thread stays joinable, so at its
 *    end it suspends itself instead of deleting itself;
 *  - join: waits until the thread has suspended itself and runs on no core, then
 *    ESP-IDF's join, whose vTaskDelete(handle) frees it at once;
 *  - sgtor_threads_reap(): the same for every noted thread that has ended.
 *    Called when a thread of Tor is made or ends (for the others), regularly by
 *    the session, by simplego_tor_stopped() and by the wipe.
 * sgtor_threads_unreaped() counts the records: a thread counts until its stack
 * and control block are freed (a task deleted by the idle task leaves
 * FreeRTOS's task list before its stack is freed).
 * Every other thread passes to ESP-IDF unchanged. The idle task's priority and
 * the scheduler are not touched.
 *
 * Copyright (C) 2026 Sascha Dämgen, IT & MORE Systems
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <errno.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "sdkconfig.h"
#include "esp_heap_caps.h"
#include "esp_pthread.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

int __real_pthread_create(pthread_t *thread, const pthread_attr_t *attr, void *(*fn)(void *), void *arg);
int __real_pthread_join(pthread_t thread, void **retval);
int __real_pthread_detach(pthread_t thread);
extern void *__real_heap_caps_malloc(size_t size, uint32_t caps);
extern void __real_heap_caps_free(void *p);
extern bool sgtor_region_tor_name(const char *name);   /* sg_tor_arena.c */

typedef struct reap {
    struct reap *next;
    pthread_t thread;
    void *(*fn)(void *);
    void *arg;
    TaskHandle_t task;      /* set by the thread itself, first */
    atomic_bool returned;   /* its function returned (its end follows) */
    atomic_uint idf;        /* lab, off: detached the ESP-IDF way: 1 detached, 2 its function returned */
    bool made, detached, claimed;
} reap_t;

static portMUX_TYPE lock = portMUX_INITIALIZER_UNLOCKED;
static reap_t *list;
static atomic_uint live;
#if CONFIG_SIMPLEGO_TOR_LAB_THREADS_170   /* #170: laboratory only */
static atomic_uint reaped;
static atomic_bool off;     /* ESP-IDF's own way, for the comparison */
#define REAP_OFF() atomic_load(&off)
#define REAPED() atomic_fetch_add(&reaped, 1)
void sgtor_threads_reap_off(bool on) { atomic_store(&off, on); }
unsigned sgtor_threads_reaped(void) { return atomic_load(&reaped); }
#else
#define REAP_OFF() false
#define REAPED() ((void)0)
#endif

unsigned sgtor_threads_unreaped(void) { return atomic_load(&live); }

static void drop(reap_t *r)
{
    portENTER_CRITICAL(&lock);
    for (reap_t **p = &list; *p; p = &(*p)->next) if (*p == r) { *p = r->next; break; }
    portEXIT_CRITICAL(&lock);
    __real_heap_caps_free(r);
    atomic_fetch_sub(&live, 1);
}

static reap_t *find(pthread_t t)
{
    reap_t *r;
    portENTER_CRITICAL(&lock);
    for (r = list; r && !(r->made && r->thread == t); r = r->next) { }
    portEXIT_CRITICAL(&lock);
    return r;
}

/* The thread has done everything: it suspended itself (pthread_exit's last
 * step) and runs on no core (eTaskGetState: a current task is eRunning). */
static bool ended(const reap_t *r)
{
    return atomic_load(&r->returned) && eTaskGetState(r->task) == eSuspended;
}

unsigned sgtor_threads_reap(void)
{
    unsigned n = 0;
    for (;;) {
        reap_t *r;
        /* One at a time: claim it, free it outside the lock. */
        portENTER_CRITICAL(&lock);
        for (r = list; r; r = r->next) if (r->made && r->detached && !r->claimed && ended(r)) { r->claimed = true; break; }
        portEXIT_CRITICAL(&lock);
        if (!r) return n;
        (void)__real_pthread_join(r->thread, NULL);   /* already ended: frees its stack and control block here */
        drop(r);
        REAPED();
        n++;
    }
}

static void *run(void *arg)
{
    reap_t *r = arg;
    r->task = xTaskGetCurrentTaskHandle();
    void *ret = r->fn(r->arg);
    (void)sgtor_threads_reap();   /* the others that have ended */
    atomic_store(&r->returned, true);
    if (atomic_fetch_or(&r->idf, 2) & 1) drop(r);
    return ret;
}

int __wrap_pthread_create(pthread_t *thread, const pthread_attr_t *attr, void *(*fn)(void *), void *arg)
{
    esp_pthread_cfg_t cfg;
    const char *name = esp_pthread_get_cfg(&cfg) == ESP_OK ? cfg.thread_name : NULL;
    if (!name && esp_pthread_get_cfg(&cfg) == ESP_OK && cfg.inherit_cfg) name = pcTaskGetName(NULL);
    if (!name || !sgtor_region_tor_name(name) || (attr && attr->detachstate == PTHREAD_CREATE_DETACHED)) {
        return __real_pthread_create(thread, attr, fn, arg);
    }
    (void)sgtor_threads_reap();   /* their stacks are free for this one */
    reap_t *r = __real_heap_caps_malloc(sizeof *r, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    if (!r) return __real_pthread_create(thread, attr, fn, arg);
    *r = (reap_t){ .fn = fn, .arg = arg };
    atomic_fetch_add(&live, 1);
    portENTER_CRITICAL(&lock);
    r->next = list;
    list = r;
    portEXIT_CRITICAL(&lock);
    pthread_t t = 0;
    int rc = __real_pthread_create(&t, attr, run, r);
    if (rc != 0) { drop(r); return rc; }
    portENTER_CRITICAL(&lock);
    r->thread = t;
    r->made = true;
    portEXIT_CRITICAL(&lock);
    *thread = t;
    return 0;
}

int __wrap_pthread_detach(pthread_t thread)
{
    reap_t *r = find(thread);
    if (!r) return __real_pthread_detach(thread);
    if (REAP_OFF()) {
        if (atomic_fetch_or(&r->idf, 1) & 2) drop(r);
        return __real_pthread_detach(thread);
    }
    portENTER_CRITICAL(&lock);
    r->detached = true;
    portEXIT_CRITICAL(&lock);
    (void)sgtor_threads_reap();
    return 0;
}

int __wrap_pthread_join(pthread_t thread, void **retval)
{
    reap_t *r = find(thread);
    if (!r) return __real_pthread_join(thread, retval);
    if (r->detached) return EINVAL;
    if (!REAP_OFF()) {
        TickType_t d = 1;
        while (!ended(r)) {
            vTaskDelay(d);
            if (d < pdMS_TO_TICKS(10)) d++;
        }
    }
    int rc = __real_pthread_join(thread, retval);
    if (rc == 0) drop(r);
    return rc;
}
