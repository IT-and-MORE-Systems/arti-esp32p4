/**
 * test_reap_169.c - #169: Tor's ended threads are freed without FreeRTOS's idle
 * task (sg_tor_reap.c), on a model of ESP-IDF 6.1.1's pthread.c and tasks.c:
 *  - a thread that ends: joinable and not joined yet -> it suspends itself; detached
 *    -> vTaskDelete(NULL): its stack waits for the idle task;
 *  - vTaskDelete(other): freed at once if it runs on no core, else by the idle task;
 *  - the last step of a thread's end (suspending itself) takes a moment, in which
 *    it is still current on its core.
 * The idle task never runs here (the load). "idf" as argument: without the
 * fix (sgtor_threads_reap_off): the leftovers of #168 must appear.
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <pthread.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "esp_pthread.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

int __wrap_pthread_create(pthread_t *t, const pthread_attr_t *a, void *(*fn)(void *), void *arg);
int __wrap_pthread_join(pthread_t t, void **r);
int __wrap_pthread_detach(pthread_t t);
extern unsigned sgtor_threads_reap(void), sgtor_threads_unreaped(void), sgtor_threads_reaped(void);
extern void sgtor_threads_reap_off(bool on);

static int failures, checks;
#define CHECK(c, ...) do { checks++; if (!(c)) { failures++; printf("FAIL line %d: ", __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

struct h_task { char name[16]; void *(*fn)(void *); void *arg, *ret; eTaskState st; bool exited, detached, stack, waits_idle; };
static struct h_task T[64];
static unsigned n_tasks;
static struct h_task device = { .name = "device", .st = eRunning }, *cur = &device;
static const char *next_name;
static int depth;
void h_enter(void) { depth++; }
void h_exit(void) { depth--; }
void *__real_heap_caps_malloc(size_t n, uint32_t c) { (void)c; CHECK(depth == 0, "heap in the lock"); return malloc(n); }
void __real_heap_caps_free(void *p) { CHECK(depth == 0, "heap in the lock"); free(p); }
bool sgtor_region_tor_name(const char *n) { return n && strncmp(n, "tor-", 4) == 0; }
esp_err_t esp_pthread_get_cfg(esp_pthread_cfg_t *p)
{
    if (!next_name) return ESP_ERR_NOT_FOUND;
    *p = (esp_pthread_cfg_t){ next_name[0] ? next_name : NULL, true };
    return ESP_OK;
}
TaskHandle_t xTaskGetCurrentTaskHandle(void) { return cur; }
eTaskState eTaskGetState(TaskHandle_t t) { CHECK(t->stack, "state of a freed task"); return t->st; }
const char *pcTaskGetName(TaskHandle_t t) { return (t ? t : cur)->name; }

static void task_delete(struct h_task *t)
{
    if (t->st == eRunning) { t->waits_idle = true; t->st = eDeleted; return; }
    t->stack = false; t->st = eDeleted;
}
int __real_pthread_create(pthread_t *t, const pthread_attr_t *a, void *(*fn)(void *), void *arg)
{
    struct h_task *k = &T[n_tasks++];
    *k = (struct h_task){ .fn = fn, .arg = arg, .st = eBlocked, .stack = true, .detached = a && a->detachstate == PTHREAD_CREATE_DETACHED };
    strcpy(k->name, next_name && next_name[0] ? next_name : cur->name);
    *t = (pthread_t)k;
    return 0;
}
int __real_pthread_join(pthread_t t, void **r)
{
    struct h_task *k = (struct h_task *)t;
    CHECK(depth == 0, "join in the lock");
    if (k->detached) return 45;
    CHECK(k->exited, "join of a thread that runs (the model has no wait)");
    if (r) *r = k->ret;
    task_delete(k);
    return 0;
}
int __real_pthread_detach(pthread_t t)
{
    struct h_task *k = (struct h_task *)t;
    if (k->exited) task_delete(k); else k->detached = true;
    return 0;
}
/* The thread runs its function to the end; `last` steps are left (still current). */
static void run_to_exit(pthread_t t)
{
    struct h_task *k = (struct h_task *)t, *was = cur;
    cur = k; k->st = eRunning;
    k->ret = k->fn(k->arg);
    k->exited = true;
    cur = was;
    if (k->detached) task_delete(k);   /* pthread_exit: vTaskDelete(NULL) */
}
static void suspend(pthread_t t) { struct h_task *k = (struct h_task *)t; if (k->st == eRunning && k->exited) k->st = eSuspended; }
static pthread_t joinee;
void vTaskDelay(TickType_t n) { (void)n; static int k; if (joinee && ++k >= 3) { k = 0; suspend(joinee); } }

static void *work(void *a) { return a; }
static unsigned held(void) { unsigned n = 0; for (unsigned i = 0; i < n_tasks; i++) n += T[i].stack; return n; }
static unsigned idle_waits(void) { unsigned n = 0; for (unsigned i = 0; i < n_tasks; i++) n += T[i].waits_idle; return n; }

int main(int argc, char **argv)
{
    bool idf = argc > 1 && strcmp(argv[1], "idf") == 0;
    sgtor_threads_reap_off(idf);
    pthread_t a, b, c, d;
    void *ret = NULL;
    /* 1: detached while it runs (the runtime's shutdown), then it ends */
    next_name = "tor-rt";
    CHECK(__wrap_pthread_create(&a, NULL, work, (void *)1) == 0 && __wrap_pthread_create(&b, NULL, work, (void *)2) == 0, "create");
    CHECK(sgtor_threads_unreaped() == 2, "two threads counted");
    __wrap_pthread_detach(a);
    CHECK(sgtor_threads_reap() == 0 && held() == 2, "a running thread is not freed");
    run_to_exit(a);
    if (!idf) {
        CHECK(sgtor_threads_reap() == 0 && sgtor_threads_unreaped() == 2, "still current on its core: not freed, still counted");
        suspend(a);
    }
    (void)sgtor_threads_reap();
    CHECK(held() == 1 && idle_waits() == 0, "1: a detached thread is freed without the idle task (stacks held %u, waiting for idle %u)", held(), idle_waits());
    /* 2: joined while its last step runs on the other core */
    run_to_exit(b);
    joinee = b;
    CHECK(__wrap_pthread_join(b, &ret) == 0 && ret == (void *)2, "join gives its value");
    joinee = 0;
    CHECK(held() == 0 && idle_waits() == 0, "2: a joined thread is freed by the joiner (stacks held %u, waiting for idle %u)", held(), idle_waits());
    if (!idf) CHECK(sgtor_threads_unreaped() == 0, "none left");
    /* 3: a thread that ends frees another; one that ended before its detach */
    CHECK(__wrap_pthread_create(&a, NULL, work, NULL) == 0 && __wrap_pthread_create(&b, NULL, work, NULL) == 0, "create");
    run_to_exit(a); suspend(a);
    if (!idf) {
        unsigned was = held();
        __wrap_pthread_detach(b);
        __wrap_pthread_detach(a);
        CHECK(held() == was - 1, "3: ended before the detach: freed there");
        CHECK(__wrap_pthread_create(&c, NULL, work, NULL) == 0, "create");
        run_to_exit(b); suspend(b);
        run_to_exit(c);
        CHECK(!((struct h_task *)b)->stack, "3: freed by a thread that ends");
        suspend(c);
        __wrap_pthread_detach(c);
        CHECK(held() == 0 && sgtor_threads_unreaped() == 0, "3: all freed");
        /* 4: every other thread passes unchanged */
        next_name = "uart";
        CHECK(__wrap_pthread_create(&d, NULL, work, NULL) == 0 && sgtor_threads_unreaped() == 0, "4: a device thread is not counted");
        __wrap_pthread_detach(d);
        CHECK(((struct h_task *)d)->detached, "4: its detach is ESP-IDF's");
        /* 5: an inherited name of a Tor thread */
        struct h_task tor = { .name = "tor-main", .st = eRunning };
        cur = &tor; next_name = "";
        CHECK(__wrap_pthread_create(&d, NULL, work, NULL) == 0 && sgtor_threads_unreaped() == 1, "5: inherited name: counted");
        cur = &device;
        __wrap_pthread_detach(d); run_to_exit(d); suspend(d);
        CHECK(sgtor_threads_reap() == 1 && sgtor_threads_unreaped() == 0, "5: freed");
    }
    printf("REAP169 %s: %d checks, %d failures: %s\n", idf ? "without the fix" : "with the fix", checks, failures, failures ? "FAIL" : "PASS");
    return failures ? 1 : 0;
}
