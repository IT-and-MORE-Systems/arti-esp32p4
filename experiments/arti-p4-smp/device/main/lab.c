/* #086 (LAB ONLY): the C services the Tor archive imports (#080-#084), taken
 * from the #084 image without its probe entry points: allocation in PSRAM,
 * resource rows, the libc clock, priorities and the task watchdog counter. */
#include <inttypes.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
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
    MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL, MALLOC_CAP_8BIT | MALLOC_CAP_SPIRAM
};

void lab_alloc_failed(size_t bytes, uint32_t requested, const char *function)
{
    (void)bytes;
    (void)function;
    unsigned tier = requested & MALLOC_CAP_SPIRAM ? 1 : requested & MALLOC_CAP_INTERNAL ? 0 : 2;
    atomic_fetch_add_explicit(&failures[tier], 1, memory_order_relaxed);
}

/* #080: every Rust allocation goes to PSRAM. */
void *lab_alloc(size_t bytes, size_t alignment) { return heap_caps_aligned_alloc(alignment, bytes, caps[1]); }
/* #082: the C libraries inside the Tor archive, renamed by the archive build. */
void *tor_c_malloc(size_t bytes) { return heap_caps_malloc(bytes, caps[1]); }
void *tor_c_calloc(size_t n, size_t bytes) { return heap_caps_calloc(n, bytes, caps[1]); }
void *tor_c_realloc(void *p, size_t bytes) { return heap_caps_realloc(p, bytes, caps[1]); }
unsigned lab_alloc_failures(void)
{
    return atomic_load(&failures[0]) + atomic_load(&failures[1]) + atomic_load(&failures[2]);
}
int lab_external(const void *p) { return esp_ptr_external_ram(p); }
int lab_core(void) { return xPortGetCoreID(); }
int lab_profile(void) { return 'S'; }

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

extern unsigned network_epoch(void);
size_t tor_resources(int64_t *out, size_t n)
{
    if (n < 10) return 0;
    multi_heap_info_t in, ps;
    heap_caps_get_info(&in, caps[0]);
    heap_caps_get_info(&ps, caps[1]);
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

/* The core sets the clock (sg_time_set); Arti's process clock already
 * follows it. Kept for the #084 code paths that call it. */
void tor_set_libc_time(int64_t ms)
{
    struct timeval tv = {.tv_sec = ms / 1000, .tv_usec = (ms % 1000) * 1000};
    settimeofday(&tv, NULL);
}
