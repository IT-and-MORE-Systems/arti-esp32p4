/**
 * test_sync_137.c - #137 host test: Tor's mutexes and condition variables in
 * the region (sg_tor_sync.c over sg_tor_arena.c and ESP-IDF 6.1.1's heap).
 *
 * The four __real_ functions stand for ESP-IDF's: they take ESP-IDF's sizes
 * from the internal heap (8 + 92 B a mutex, 12 + 92 B a condition variable:
 * pthread.c, pthread_cond_var.c, the Phone's comm-050). A FreeRTOS semaphore
 * model (one thread) stands for queue.c.
 *
 *  - placement: on Tor's thread (named by sgtor_thread_next) with a region, the
 *    object is one region block and nothing comes from internal RAM; on
 *    another task, or without the name, ESP-IDF's path (internal) runs;
 *  - 20 stop/start cycles: each start makes #136's count (240 mutexes, 36
 *    condition variables) and the stop destroys them; internal RAM free and the
 *    region's blocks and bytes after each stop stay within 256 B of cycle 1;
 *  - destroy refuses a held mutex and a condition variable with a waiter
 *    (EBUSY, the object stays), as ESP-IDF;
 *  - the region full: Tor's objects go to ESP-IDF's path (counted), never fail;
 *  - the foreign figure stays exact (sync blocks are Tor's counted heap).
 *
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <errno.h>
#include "pthread.h"
#include "sys/lock.h"
#include "freertos/semphr.h"
#include "esp_heap_caps.h"
#include "esp_heap_caps_init.h"
#include "heap_private.h"
#include "simplego_tor_start.h"

uintptr_t host_psram_lo, host_psram_hi;
extern const char *host_task_name;

extern void *sgtor_heap_alloc(size_t bytes, size_t align);
extern void sgtor_heap_free(void *p);
extern void sgtor_region_thread_name(const char *name);
extern size_t sgtor_region_foreign(int64_t out[4]);
extern size_t sgtor_region_sync(int64_t *out, size_t n);
extern size_t sgtor_region_dma(int64_t out[3]);
extern unsigned char *host_stack_start;
int __wrap_pthread_mutex_init(pthread_mutex_t *m, const pthread_mutexattr_t *attr);
int __wrap_pthread_mutex_destroy(pthread_mutex_t *m);
int __wrap_pthread_cond_init(pthread_cond_t *cv, const pthread_condattr_t *attr);
int __wrap_pthread_cond_destroy(pthread_cond_t *cv);

#define INTERNAL_LEN (512u * 1024u)
#define PSRAM_LEN (16u * 1024u * 1024u)
#define REGION_LEN (4u * 1024u * 1024u)

static int failures;
#define CHECK(c, ...) do { if (!(c)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static uint8_t *region;
static bool in_region(const void *p) { return p && (const uint8_t *)p >= region && (const uint8_t *)p < region + REGION_LEN; }

static heap_t internal_heap;
static void boot(void)
{
    static uint8_t iram[INTERNAL_LEN] __attribute__((aligned(16)));
    static uint8_t pram[PSRAM_LEN] __attribute__((aligned(16)));
    host_psram_lo = (uintptr_t)pram;
    host_psram_hi = (uintptr_t)pram + PSRAM_LEN;
    internal_heap.caps[0] = MALLOC_CAP_INTERNAL | MALLOC_CAP_DEFAULT | MALLOC_CAP_8BIT | MALLOC_CAP_32BIT | MALLOC_CAP_DMA;
    internal_heap.start = (intptr_t)iram;
    internal_heap.end = (intptr_t)iram + INTERNAL_LEN;
    internal_heap.heap = multi_heap_register(iram, INTERNAL_LEN);
    SLIST_INSERT_HEAD(&registered_heaps, &internal_heap, next);
    const uint32_t ps_caps[3] = { MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT, 0, MALLOC_CAP_8BIT | MALLOC_CAP_32BIT };
    CHECK(heap_caps_add_region_with_caps(ps_caps, (intptr_t)pram, (intptr_t)pram + PSRAM_LEN) == ESP_OK, "psram heap");
    region = heap_caps_aligned_alloc(16, REGION_LEN, MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT);
    CHECK(region != NULL, "region block");
    CHECK(simplego_tor_set_arena(region, REGION_LEN) == ESP_OK, "set_arena");
}

/* ---- FreeRTOS model (one thread) ---- */
#define MAGIC 0x5e3a
static void *me = (void *)0x1234;
static int live_sems;
static SemaphoreHandle_t mk(StaticSemaphore_t *b, int kind)
{
    memset(b, 0, sizeof *b);
    b->kind = kind; b->live = 1; b->magic = MAGIC;
    live_sems++;
    return b;
}
SemaphoreHandle_t xSemaphoreCreateMutexStatic(StaticSemaphore_t *b) { return mk(b, 1); }
SemaphoreHandle_t xSemaphoreCreateRecursiveMutexStatic(StaticSemaphore_t *b) { return mk(b, 2); }
BaseType_t xSemaphoreTake(SemaphoreHandle_t s, uint32_t t)
{
    (void)t;
    if (!s->live || s->magic != MAGIC || s->kind != 1) { failures++; printf("FAIL take on a bad object\n"); return pdFALSE; }
    if (s->count) return pdFALSE;
    s->count = 1; s->holder = me; return pdTRUE;
}
BaseType_t xSemaphoreGive(SemaphoreHandle_t s) { if (!s->count) return pdFALSE; s->count = 0; s->holder = NULL; return pdTRUE; }
BaseType_t xSemaphoreTakeRecursive(SemaphoreHandle_t s, uint32_t t)
{
    (void)t;
    if (!s->live || s->magic != MAGIC || s->kind != 2) { failures++; printf("FAIL take recursive on a bad object\n"); return pdFALSE; }
    if (s->count && s->holder != me) return pdFALSE;
    s->count++; s->holder = me; return pdTRUE;
}
BaseType_t xSemaphoreGiveRecursive(SemaphoreHandle_t s) { if (!s->count) return pdFALSE; if (--s->count == 0) s->holder = NULL; return pdTRUE; }
void *xSemaphoreGetMutexHolder(SemaphoreHandle_t s) { return s->holder; }
void vSemaphoreDelete(SemaphoreHandle_t s)
{
    if (!s->live || s->magic != MAGIC) { failures++; printf("FAIL delete twice\n"); return; }
    s->live = 0; live_sems--;
}
void *xTaskGetCurrentTaskHandle(void) { return me; }
void _lock_acquire_recursive(_lock_t *l) { CHECK(xSemaphoreTakeRecursive((SemaphoreHandle_t)*l, 0) == pdTRUE, "cond lock"); }
void _lock_release_recursive(_lock_t *l) { xSemaphoreGiveRecursive((SemaphoreHandle_t)*l); }

/* ---- ESP-IDF's own functions (the fall-back path): internal RAM ---- */
#define IDF_MUTEX 8u
#define IDF_COND 12u
#define IDF_QUEUE 92u
typedef struct { void *queue; uint32_t pad; } idf_obj_t;
static int real_mutex, real_cond;
static uint32_t idf_alloc(size_t head)
{
    idf_obj_t *o = heap_caps_malloc(head < sizeof(idf_obj_t) ? sizeof(idf_obj_t) : head, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    o->queue = heap_caps_malloc(IDF_QUEUE, MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    return (uint32_t)(uintptr_t)o;
}
static void idf_free(uint32_t h) { idf_obj_t *o = (idf_obj_t *)(uintptr_t)h; heap_caps_free(o->queue); heap_caps_free(o); }
int __real_pthread_mutex_init(pthread_mutex_t *m, const pthread_mutexattr_t *a) { (void)a; *m = idf_alloc(IDF_MUTEX); real_mutex++; return 0; }
int __real_pthread_mutex_destroy(pthread_mutex_t *m) { if (*m == PTHREAD_MUTEX_INITIALIZER) return 0; idf_free(*m); real_mutex--; return 0; }
int __real_pthread_cond_init(pthread_cond_t *c, const pthread_condattr_t *a) { (void)a; *c = idf_alloc(IDF_COND); real_cond++; return 0; }
int __real_pthread_cond_destroy(pthread_cond_t *c) { if (*c == PTHREAD_COND_INITIALIZER) return 0; idf_free(*c); real_cond--; return 0; }

static size_t internal_free(void) { return heap_caps_get_free_size(MALLOC_CAP_INTERNAL); }
static void region_figures(size_t *blocks, size_t *bytes)
{
    multi_heap_info_t i;
    heap_caps_get_info(&i, MALLOC_CAP_PID7);
    *blocks = i.allocated_blocks;
    *bytes = i.total_allocated_bytes;
}

#define N_MUTEX 240
#define N_COND 36
static pthread_mutex_t mx[N_MUTEX];
static pthread_cond_t cv[N_COND];

/* One start: #136's count, every kind used once; the stop destroys all. */
static void one_cycle(void)
{
    pthread_mutexattr_t normal = { 1, PTHREAD_MUTEX_NORMAL }, rec = { 1, PTHREAD_MUTEX_RECURSIVE };
    for (int i = 0; i < N_MUTEX; i++) {
        CHECK(__wrap_pthread_mutex_init(&mx[i], i % 7 == 0 ? &rec : &normal) == 0, "mutex init %d", i);
        CHECK(in_region((void *)(uintptr_t)mx[i]), "mutex %d in the region", i);
        idf_obj_t *o = (idf_obj_t *)(uintptr_t)mx[i];
        SemaphoreHandle_t s = o->queue;   /* ESP-IDF's layout: the handle first */
        CHECK(in_region(s), "mutex %d's FreeRTOS object in the region", i);
        if (i % 7 == 0) { CHECK(xSemaphoreTakeRecursive(s, 0) && xSemaphoreTakeRecursive(s, 0), "recursive"); xSemaphoreGiveRecursive(s); xSemaphoreGiveRecursive(s); }
        else { CHECK(xSemaphoreTake(s, 0) == pdTRUE, "take"); xSemaphoreGive(s); }
    }
    for (int i = 0; i < N_COND; i++) {
        CHECK(__wrap_pthread_cond_init(&cv[i], NULL) == 0, "cond init %d", i);
        CHECK(in_region((void *)(uintptr_t)cv[i]), "cond %d in the region", i);
    }
    for (int i = 0; i < N_MUTEX; i++) CHECK(__wrap_pthread_mutex_destroy(&mx[i]) == 0, "mutex destroy %d", i);
    for (int i = 0; i < N_COND; i++) CHECK(__wrap_pthread_cond_destroy(&cv[i]) == 0, "cond destroy %d", i);
}

int main(void)
{
    boot();
    sgtor_region_thread_name("tor-rt");

    /* Placement: another task, then Tor's. */
    host_task_name = "smp_net";
    size_t f0 = internal_free();
    pthread_mutex_t dev = 0;
    CHECK(__wrap_pthread_mutex_init(&dev, NULL) == 0 && !in_region((void *)(uintptr_t)dev) && real_mutex == 1, "a device task's mutex: ESP-IDF's path");
    CHECK(f0 - internal_free() >= IDF_MUTEX + IDF_QUEUE, "it took internal RAM (%zu B)", f0 - internal_free());
    CHECK(__wrap_pthread_mutex_destroy(&dev) == 0 && real_mutex == 0 && internal_free() == f0, "and gave it back");

    host_task_name = "tor-rt";
    size_t in_before = internal_free();
    pthread_mutex_t t = 0;
    CHECK(__wrap_pthread_mutex_init(&t, NULL) == 0 && in_region((void *)(uintptr_t)t) && real_mutex == 0, "Tor's mutex in the region");
    CHECK(internal_free() == in_before, "no internal RAM for it");
    int64_t fr[4];
    sgtor_region_foreign(fr);
    CHECK(fr[0] == 0 && fr[1] == 1, "foreign stays 0 and exact (%lld, %lld)", (long long)fr[0], (long long)fr[1]);
    /* Busy: held mutex, condition variable with a waiter. */
    SemaphoreHandle_t ts = ((idf_obj_t *)(uintptr_t)t)->queue;
    xSemaphoreTake(ts, 0);
    me = (void *)0x9999;   /* another task asks to destroy it */
    CHECK(__wrap_pthread_mutex_destroy(&t) == EBUSY && in_region((void *)(uintptr_t)t), "a held mutex is not destroyed");
    me = (void *)0x1234;
    xSemaphoreGive(ts);
    CHECK(__wrap_pthread_mutex_destroy(&t) == 0, "free once given back");
    pthread_cond_t c = 0;
    CHECK(__wrap_pthread_cond_init(&c, NULL) == 0, "cond");
    struct w { void *sem; struct w *next; struct w **prev; } waiter;
    struct { _lock_t lock; struct w *first; struct w **last; } *cc = (void *)(uintptr_t)c;
    CHECK(cc->first == NULL && cc->last == &cc->first, "waiter list empty, as TAILQ_INIT");
    cc->first = &waiter; waiter.next = NULL; waiter.prev = &cc->first; cc->last = &waiter.next;
    CHECK(__wrap_pthread_cond_destroy(&c) == EBUSY, "a condition variable with a waiter is not destroyed");
    cc->first = NULL; cc->last = &cc->first;
    CHECK(__wrap_pthread_cond_destroy(&c) == 0 && c == 0, "destroyed without waiters");
    /* Static initializers pass to ESP-IDF. */
    pthread_mutex_t s = PTHREAD_MUTEX_INITIALIZER;
    CHECK(__wrap_pthread_mutex_destroy(&s) == 0, "static initializer");
    CHECK(live_sems == 0, "every FreeRTOS object deleted (%d)", live_sems);

    /* 20 stop/start cycles: flat after the first. */
    size_t in_c1 = 0, blk_c1 = 0, byt_c1 = 0, in_low = (size_t)-1;
    int64_t worst_in = 0, worst_blk = 0, worst_byt = 0;
    for (int n = 1; n <= 20; n++) {
        one_cycle();
        size_t blk, byt;
        region_figures(&blk, &byt);
        size_t in = internal_free();
        if (in < in_low) in_low = in;
        if (n == 1) { in_c1 = in; blk_c1 = blk; byt_c1 = byt; }
        int64_t d_in = (int64_t)in_c1 - (int64_t)in, d_blk = (int64_t)blk - (int64_t)blk_c1, d_byt = (int64_t)byt - (int64_t)byt_c1;
        if (d_in > worst_in) worst_in = d_in;
        if (d_blk > worst_blk) worst_blk = d_blk;
        if (d_byt > worst_byt) worst_byt = d_byt;
    }
    CHECK(worst_in <= 256 && worst_byt <= 256 && worst_blk == 0, "flat over 20 cycles: internal %lld B, region %lld B, %lld blocks",
          (long long)worst_in, (long long)worst_byt, (long long)worst_blk);
    CHECK(in_c1 == in_before && real_mutex == 0 && real_cond == 0, "no internal RAM in any cycle");
    CHECK(live_sems == 0, "every FreeRTOS object deleted after the cycles (%d)", live_sems);
    int64_t sy[9];
    CHECK(sgtor_region_sync(sy, 9) == 9 && sy[0] == 0 && sy[1] == 0 && sy[2] == 1 + 20 * N_MUTEX && sy[3] == 1 + 20 * N_COND && sy[6] == 2,
          "sync row %lld %lld %lld %lld busy %lld", (long long)sy[0], (long long)sy[1], (long long)sy[2], (long long)sy[3], (long long)sy[6]);
    /* The same cycle on ESP-IDF's path: what moves out of internal RAM. */
    host_task_name = "smp_net";
    size_t idf_low = internal_free();
    for (int i = 0; i < N_MUTEX; i++) __wrap_pthread_mutex_init(&mx[i], NULL);
    for (int i = 0; i < N_COND; i++) __wrap_pthread_cond_init(&cv[i], NULL);
    size_t idf_used = idf_low - internal_free();
    for (int i = 0; i < N_MUTEX; i++) __wrap_pthread_mutex_destroy(&mx[i]);
    for (int i = 0; i < N_COND; i++) __wrap_pthread_cond_destroy(&cv[i]);
    host_task_name = "tor-rt";

    /* The region full: Tor's objects take ESP-IDF's path, counted. */
    void *fill[4096];
    int nf = 0;
    while (nf < 4096 && (fill[nf] = sgtor_heap_alloc(64 * 1024, 0)) && in_region(fill[nf])) nf++;
    if (nf < 4096 && fill[nf] && !in_region(fill[nf])) { sgtor_heap_free(fill[nf]); }
    void *small[65536];
    int ns = 0;
    while (ns < 65536 && (small[ns] = sgtor_heap_alloc(96, 0)) && in_region(small[ns])) ns++;
    if (ns < 65536 && small[ns]) sgtor_heap_free(small[ns]);
    pthread_mutex_t full = 0;
    CHECK(__wrap_pthread_mutex_init(&full, NULL) == 0 && !in_region((void *)(uintptr_t)full) && real_mutex == 1, "region full: ESP-IDF's path");
    sgtor_region_sync(sy, 9);
    CHECK(sy[4] == 1, "counted outside (%lld)", (long long)sy[4]);
    __wrap_pthread_mutex_destroy(&full);
    for (int i = 0; i < ns; i++) sgtor_heap_free(small[i]);
    for (int i = 0; i < nf; i++) sgtor_heap_free(fill[i]);

    /* #137: the SD card driver's DMA buffer (sdmmc_cmd.c heap_caps_malloc(n, MALLOC_CAP_DMA)). */
    {
        unsigned char *stk = sgtor_heap_alloc(4096, 0);   /* a Tor thread: its stack is in the region */
        host_stack_start = stk;
        size_t inf = internal_free();
        void *b = heap_caps_malloc(8192, MALLOC_CAP_DMA);
        CHECK(in_region(b) && ((uintptr_t)b % 128) == 0 && internal_free() == inf, "Tor's 8 KiB DMA buffer: region, aligned, no internal RAM");
        int64_t dm[3], fx[4];
        sgtor_region_dma(dm);
        sgtor_region_foreign(fx);
        CHECK(dm[0] == 1 && dm[2] >= 8192 && fx[0] == 0 && fx[1] == 1, "counted (%lld %lld), foreign %lld", (long long)dm[0], (long long)dm[2], (long long)fx[0]);
        heap_caps_free(b);
        sgtor_region_dma(dm);
        sgtor_region_foreign(fx);
        CHECK(dm[2] == 0 && fx[0] == 0, "freed: %lld B live, foreign %lld", (long long)dm[2], (long long)fx[0]);
        void *odd = heap_caps_malloc(8000, MALLOC_CAP_DMA);   /* not a multiple of the cache line: ESP-IDF's */
        CHECK(odd && !in_region(odd), "odd length left to ESP-IDF");
        heap_caps_free(odd);
        host_stack_start = (unsigned char *)&inf;              /* a device task */
        void *dev = heap_caps_malloc(8192, MALLOC_CAP_DMA);
        CHECK(dev && !in_region(dev), "a device task's DMA buffer stays internal");
        heap_caps_free(dev);
        void *dma2 = heap_caps_malloc(8192, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
        CHECK(dma2 && !in_region(dma2), "other caps unchanged");
        heap_caps_free(dma2);
        host_stack_start = NULL;
        sgtor_heap_free(stk);
    }
    printf("SYNC137 {\"cycles\":20,\"mutexes\":%d,\"condvars\":%d,\"internal_drift\":%lld,\"region_drift_bytes\":%lld,"
           "\"region_drift_blocks\":%lld,\"internal_on_idf_path\":%zu,\"internal_in_region\":0,\"block_mutex\":%lld,\"block_cond\":%lld}\n",
           N_MUTEX, N_COND, (long long)worst_in, (long long)worst_byt, (long long)worst_blk, idf_used, (long long)sy[7], (long long)sy[8]);
    printf("%s test_sync_137 (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
