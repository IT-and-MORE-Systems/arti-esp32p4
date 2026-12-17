/* #086/#092 (LAB ONLY): the C services the Tor archive imports (#080-#090):
 * allocation in PSRAM (the archive's C heap counted, #088), resource rows, the
 * libc clock, priorities and the task watchdog counter. */
#include <inttypes.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

static atomic_uint failures[3];
static atomic_uint wdt_events;
static unsigned sequence;
static const unsigned caps[] = {
    /* #130: the device's PSRAM heap (MALLOC_CAP_DEFAULT: Tor's region not counted). */
    MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL, MALLOC_CAP_8BIT | MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT
};

void lab_alloc_failed(size_t bytes, uint32_t requested, const char *function)
{
    (void)bytes;
    (void)function;
    unsigned tier = requested & MALLOC_CAP_SPIRAM ? 1 : requested & MALLOC_CAP_INTERNAL ? 0 : 2;
    atomic_fetch_add_explicit(&failures[tier], 1, memory_order_relaxed);
}

/* #080: every Rust allocation goes to PSRAM. #130: with a region to the
 * region only (the component's sg_tor_arena.c). */
extern void *sgtor_heap_alloc(size_t bytes, size_t align);
extern void sgtor_heap_free(void *p);
extern void *sgtor_heap_realloc(void *p, size_t bytes);
extern size_t sgtor_heap_largest_free(void);
extern void sgtor_heap_info(multi_heap_info_t *out);
void *lab_alloc(size_t bytes, size_t alignment) { return sgtor_heap_alloc(bytes, alignment); }
void lab_free(void *p) { sgtor_heap_free(p); }
/* #112: the heap's own realloc (in place for a shrink), and the largest free
 * block a request of 1 MiB or more must fit before it is tried. */
void *lab_realloc(void *p, size_t bytes) { return sgtor_heap_realloc(p, bytes); }
size_t lab_largest_free(void) { return sgtor_heap_largest_free(); }
/* #082/#088: the C libraries inside the Tor archive (zstd, SQLite, ring),
 * renamed by the archive build, allocate from PSRAM and are counted. A pointer
 * that did not come from here may still reach tor_c_free; the counter is
 * signed for that reason. #130: from the region. */
static atomic_int_fast64_t c_now, c_peak, c_take;
static void c_add(int64_t d)
{
    int64_t now = atomic_fetch_add(&c_now, d) + d;
    int64_t p = atomic_load(&c_peak);
    while (now > p && !atomic_compare_exchange_weak(&c_peak, &p, now)) {}
    p = atomic_load(&c_take);
    while (now > p && !atomic_compare_exchange_weak(&c_take, &p, now)) {}
}
void *tor_c_malloc(size_t bytes)
{
    void *p = sgtor_heap_alloc(bytes, 0);
    if (p) c_add((int64_t)heap_caps_get_allocated_size(p));
    return p;
}
void *tor_c_calloc(size_t n, size_t bytes)
{
    size_t total;
    if (__builtin_mul_overflow(n, bytes, &total)) return NULL;
    void *p = sgtor_heap_alloc(total, 0);
    if (p) { memset(p, 0, total); c_add((int64_t)heap_caps_get_allocated_size(p)); }
    return p;
}
void *tor_c_realloc(void *old, size_t bytes)
{
    int64_t before = old ? (int64_t)heap_caps_get_allocated_size(old) : 0;
    void *p = sgtor_heap_realloc(old, bytes);
    if (p) c_add((int64_t)heap_caps_get_allocated_size(p) - before);
    else if (bytes == 0 && old) c_add(-before);
    return p;
}
void tor_c_free(void *p)
{
    if (!p) return;
    c_add(-(int64_t)heap_caps_get_allocated_size(p));
    sgtor_heap_free(p);
}
size_t tor_c_heap(size_t *out, size_t n)
{
    if (n < 2) return 0;
    int64_t now = atomic_load(&c_now);
    out[0] = now > 0 ? (size_t)now : 0;
    out[1] = (size_t)atomic_load(&c_peak);
    return 2;
}
/* Peak since the previous call; restarts it at the current level (#090). */
size_t tor_c_heap_take(void)
{
    int64_t now = atomic_load(&c_now);
    int64_t p = atomic_exchange(&c_take, now);
    return p > 0 ? (size_t)p : 0;
}
unsigned lab_alloc_failures(void)
{
    return atomic_load(&failures[0]) + atomic_load(&failures[1]) + atomic_load(&failures[2]);
}
int lab_external(const void *p) { return esp_ptr_external_ram(p); }
int lab_core(void) { return xPortGetCoreID(); }
int lab_profile(void) { return 'D'; }

void lab_event(const char *event, int64_t value)
{
    printf("SG27 {\"event\":\"%s\",\"value\":%" PRId64 "}\n", event, value);
}

void lab_phase(unsigned phase, unsigned cycle)
{
    struct { size_t free, min, largest; } sample[2];
    for (unsigned i = 0; i < 2; ++i) {
        multi_heap_info_t info;
        heap_caps_get_info(&info, caps[i]);
        sample[i].free = info.total_free_bytes;
        sample[i].min = info.minimum_free_bytes;
        sample[i].largest = info.largest_free_block;
    }
    printf("SG27 {\"event\":\"phase\",\"seq\":%u,\"phase\":%u,\"cycle\":%u,\"us\":%" PRId64
           ",\"internal\":[%zu,%zu,%zu,%u],\"psram\":[%zu,%zu,%zu,%u],\"tasks\":%u}\n",
           ++sequence, phase, cycle, esp_timer_get_time(),
           sample[0].free, sample[0].min, sample[0].largest, atomic_load(&failures[0]),
           sample[1].free, sample[1].min, sample[1].largest, atomic_load(&failures[1]),
           (unsigned)uxTaskGetNumberOfTasks());
}

/* #082: count task-watchdog events (the TWDT calls this from its ISR). */
void esp_task_wdt_isr_user_handler(void) { atomic_fetch_add(&wdt_events, 1); }
unsigned tor_wdt_events(void) { return atomic_load(&wdt_events); }
/* #082: Tor runtime threads run at idle priority. */
void tor_lower_priority(void) { vTaskPrioritySet(NULL, tskIDLE_PRIORITY); }
/* #098: the stored consensus's parse at the main task's priority (1), the
 * microdescriptors' at idle: the consensus is needed first. */
extern unsigned sgtor_task_priority_cap(unsigned p);
void tor_task_priority(unsigned p) { vTaskPrioritySet(NULL, sgtor_task_priority_cap(p)); }

extern unsigned network_epoch(void);
size_t tor_resources(int64_t *out, size_t n)
{
    if (n < 10) return 0;
    multi_heap_info_t in, ps;
    heap_caps_get_info(&in, caps[0]);
    sgtor_heap_info(&ps);   /* #130: the region when Tor has one */
    out[0] = in.total_free_bytes; out[1] = in.minimum_free_bytes; out[2] = in.largest_free_block;
    out[3] = ps.total_free_bytes; out[4] = ps.minimum_free_bytes; out[5] = ps.largest_free_block;
    out[6] = heap_caps_get_free_size(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    out[7] = uxTaskGetNumberOfTasks();
    out[8] = network_epoch();
    out[9] = lab_alloc_failures();
    return 10;
}

/* IDF reports stack high-water marks in bytes. Task names stay out of UART. */
void tor_stacks(unsigned phase)
{
    static TaskStatus_t tasks[48];
    unsigned count = uxTaskGetSystemState(tasks, 48, NULL);
    for (unsigned i = 0; i < count; i++) {
        uint32_t hash = 2166136261u;
        for (const char *p = tasks[i].pcTaskName; *p; ++p) hash = (hash ^ (uint8_t)*p) * 16777619u;
        printf("SG52 STACK %u %08lx %lu\n", phase, (unsigned long)hash, (unsigned long)tasks[i].usStackHighWaterMark);
    }
}

/* #092: Tor sets the libc clock (with the core's, simplego_tor_clock_set). */
void tor_set_libc_time(int64_t ms)
{
    struct timeval tv = {.tv_sec = ms / 1000, .tv_usec = (ms % 1000) * 1000};
    settimeofday(&tv, NULL);
}
