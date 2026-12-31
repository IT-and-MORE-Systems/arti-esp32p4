/**
 * test_tasks_167.c - #167: the task census behind simplego_tor_stopped() and
 * the wipe, and the wipe's hold, on ESP-IDF 6.1.1's own heap code.
 * 1. 70 tasks, one of them Tor's: still running (before: 64 fit, 0 reported,
 *    "stopped"), the wipe refuses.
 * 2. Two callers at once (the second inside the first's listing): each has its
 *    own list (before: one static array for both).
 * 3. The list grows while it is taken: still running, never "none".
 * 4. No memory for a list: still running. The region's used bytes never change.
 * 5. The wipe's hold: refused while a device call is in flight (nothing wiped),
 *    held during the wipe, released after it and after a refusal.
 * 6. #182: a call in flight is waited for up to 500 ms, with nothing held: it
 *    ends in time (wiped) or not (refused, "call"). A thread or the session's
 *    work is refused at once and named.
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_heap_caps_init.h"
#include "heap_private.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "simplego_tor_start.h"

uintptr_t host_psram_lo, host_psram_hi;
extern void *sgtor_heap_alloc(size_t bytes, size_t align);
extern void sgtor_heap_free(void *p);
#ifndef WITHOUT_HOLD
extern void sgtor_set_wipe_hold(bool (*f)(bool on));
extern void sgtor_set_stopped_probe(uint32_t (*f)(uint32_t *out, size_t n));
extern uint32_t sgtor_region_wipe_why(uint32_t *waited_ms);
extern const char *sgtor_region_wipe_reason(uint32_t why);
#endif

#define INTERNAL_LEN (512u * 1024u)
#define PSRAM_LEN (20u * 1024u * 1024u)
#define REGION_LEN 8000000u
static int failures, checks;
#define CHECK(c, ...) do { checks++; if (!(c)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static unsigned n_tasks = 10, reported_less;
static bool tor_there, nested, nesting;
static unsigned char tor_stack_elsewhere[16];
static unsigned char *tor_stack;
static TaskStatus_t *lists[2];
static unsigned n_lists;
UBaseType_t uxTaskGetNumberOfTasks(void) { return n_tasks - reported_less; }
UBaseType_t uxTaskGetSystemState(TaskStatus_t *out, UBaseType_t n, void *t)
{
    (void)t;
    if (n_lists < 2) lists[n_lists++] = out;
    if (n < n_tasks) return 0;
    if (nested && !nesting) {   /* another caller while this one lists */
        nesting = true;
        simplego_tor_stopped_t s;
        (void)simplego_tor_stopped(&s);
        nesting = false;
    }
    for (unsigned i = 0; i < n_tasks; i++) out[i] = (TaskStatus_t){ NULL, "dev", 100, tor_stack_elsewhere };
    if (tor_there) out[n_tasks - 1].pxStackBase = tor_stack;
    return n_tasks;
}

#ifndef WITHOUT_HOLD
static unsigned calls_in_flight, holds, releases;
static bool held;
static bool hold(bool on)
{
    if (!on) { releases++; held = false; return true; }
    if (calls_in_flight) return false;
    holds++; held = true;
    return true;
}
/* #182 */
static int64_t call_ends_us;
static uint32_t probe_bits;
static bool held_in_delay;
static uint32_t probe(uint32_t *out, size_t n) { for (size_t i = 0; i < n && out; i++) out[i] = 0; return probe_bits; }
static void on_delay(void)
{
    if (held) held_in_delay = true;
    if (call_ends_us && host_time_us >= call_ends_us) { calls_in_flight = 0; probe_bits &= ~SG_TOR_RUN_CALL; }
}
static bool refused_as(const char *word, uint32_t least, uint32_t most)
{
    simplego_tor_region_wipe_t w;
    uint32_t ms = 0;
    esp_err_t rc = simplego_tor_region_wipe(&w);
    uint32_t why = sgtor_region_wipe_why(&ms);
    printf("TASKS167 rc %d why 0x%x \"%s\" waited %u ms\n", (int)rc, (unsigned)why, sgtor_region_wipe_reason(why), (unsigned)ms);
    return rc == ESP_ERR_INVALID_STATE && w.wiped == 0 && w.len == 0 && !strcmp(sgtor_region_wipe_reason(why), word) && ms >= least && ms <= most && !held;
}
#endif

int main(void)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    static uint8_t iram[INTERNAL_LEN] __attribute__((aligned(16)));
    static uint8_t pram[PSRAM_LEN] __attribute__((aligned(16)));
    static heap_t internal_heap;
    host_psram_lo = (uintptr_t)pram;
    host_psram_hi = (uintptr_t)pram + PSRAM_LEN;
    internal_heap.caps[0] = MALLOC_CAP_INTERNAL | MALLOC_CAP_DEFAULT | MALLOC_CAP_8BIT | MALLOC_CAP_32BIT | MALLOC_CAP_DMA;
    internal_heap.start = (intptr_t)iram;
    internal_heap.end = (intptr_t)iram + INTERNAL_LEN;
    internal_heap.heap = multi_heap_register(iram, INTERNAL_LEN);
    SLIST_INSERT_HEAD(&registered_heaps, &internal_heap, next);
    const uint32_t ps_caps[3] = { MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT, 0, MALLOC_CAP_8BIT | MALLOC_CAP_32BIT };
    CHECK(heap_caps_add_region_with_caps(ps_caps, (intptr_t)pram, (intptr_t)pram + PSRAM_LEN) == ESP_OK, "psram heap");
    uint8_t *region = heap_caps_aligned_alloc(16, REGION_LEN, MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT);
    CHECK(region != NULL && simplego_tor_set_arena(region, REGION_LEN) == ESP_OK, "set_arena");
    tor_stack = sgtor_heap_alloc(4096, 0);
    simplego_tor_region_stats_t r0, r1;
    simplego_tor_region_stats(&r0);
    simplego_tor_stopped_t s;
    simplego_tor_region_wipe_t w;

    CHECK(simplego_tor_stopped(&s) == ESP_OK, "10 tasks, none Tor's: stopped");
    n_tasks = 70;
    CHECK(simplego_tor_stopped(&s) == ESP_OK, "70 tasks, none Tor's: stopped");
    /* 1 */
    tor_there = true;
    CHECK(simplego_tor_stopped(&s) == ESP_ERR_INVALID_STATE && (s.running & SG_TOR_RUN_TASKS) && s.tasks == 1,
          "70 tasks, one Tor's: running (bits %u, tasks %u)", (unsigned)s.running, (unsigned)s.tasks);
    CHECK(simplego_tor_region_wipe(&w) == ESP_ERR_INVALID_STATE && w.wiped == 0, "70 tasks, one Tor's: the wipe refuses (wiped %u)", (unsigned)w.wiped);
    /* 2 */
    n_tasks = 20; nested = true; n_lists = 0;
    CHECK(simplego_tor_stopped(&s) == ESP_ERR_INVALID_STATE && s.tasks == 1, "two callers: tasks %u", (unsigned)s.tasks);
    CHECK(n_lists == 2 && lists[0] != lists[1], "two callers: a list each");
    nested = false;
    /* 3 */
    tor_there = false; reported_less = 15; n_tasks = 40;
    CHECK(simplego_tor_stopped(&s) == ESP_ERR_INVALID_STATE && (s.running & SG_TOR_RUN_TASKS), "the list cannot be taken: running");
    reported_less = 0;
    /* 4 */
    n_tasks = 1000000u;
    CHECK(simplego_tor_stopped(&s) == ESP_ERR_INVALID_STATE && (s.running & SG_TOR_RUN_TASKS), "no memory for the list: running");
    n_tasks = 10;
    simplego_tor_region_stats(&r1);
    CHECK(r1.used == r0.used && r1.blocks == r0.blocks && r1.peak_since_boot == r0.peak_since_boot, "nothing of it in the region");
#ifndef WITHOUT_HOLD
    /* 5 */
    sgtor_heap_free(tor_stack);
    sgtor_set_wipe_hold(hold);
    calls_in_flight = 1;
    CHECK(simplego_tor_region_wipe(&w) == ESP_ERR_INVALID_STATE && w.wiped == 0 && !releases, "a call in flight: refused");
    calls_in_flight = 0;
    CHECK(simplego_tor_region_wipe(&w) == ESP_OK && w.not_wiped == 0 && holds == 1 && releases == 1 && !held, "held and released");
    tor_there = true;
    CHECK(simplego_tor_region_wipe(&w) == ESP_ERR_INVALID_STATE && holds == 2 && releases == 2 && !held, "a refusal releases the hold");
    /* 6 */
    uint32_t ms = 0;
    CHECK(refused_as("thread", 0, 0), "a thread: refused at once, named");
    tor_there = false;
    host_on_delay = on_delay;
    sgtor_set_stopped_probe(probe);
    calls_in_flight = 1; call_ends_us = host_time_us + 120000;
    CHECK(simplego_tor_region_wipe(&w) == ESP_OK && w.wiped > 7000000 && w.not_wiped == 0 && w.intact == 1 && !held, "a call that ends after 120 ms: wiped");
    CHECK(sgtor_region_wipe_why(&ms) == 0 && ms >= 120 && ms <= 130, "not refused, waited %u ms", (unsigned)ms);
    calls_in_flight = 1; call_ends_us = 0;
    CHECK(refused_as("call", 500, 510), "a call that does not end: refused after 500 ms");
    calls_in_flight = 0;
    probe_bits = SG_TOR_RUN_SESSION;
    CHECK(refused_as("session work", 0, 0), "the session: refused at once");
    probe_bits = SG_TOR_RUN_DIR_WORK;
    CHECK(refused_as("session work", 0, 0), "directory work: refused at once");
    probe_bits = SG_TOR_RUN_THREADS | SG_TOR_RUN_CALL;
    CHECK(refused_as("thread", 0, 0), "a thread beside a call: refused at once");
    probe_bits = SG_TOR_RUN_CALL; call_ends_us = host_time_us + 200000;   /* seen by the probe only */
    CHECK(simplego_tor_region_wipe(&w) == ESP_OK && sgtor_region_wipe_why(&ms) == 0 && ms >= 200 && ms <= 210, "a call only the probe sees: waited for (%u ms)", (unsigned)ms);
    CHECK(!held_in_delay, "nothing is held while it waits");
#endif
    printf("TASKS167 %d checks, %d failures: %s\n", checks, failures, failures ? "FAIL" : "PASS");
    return failures ? 1 : 0;
}
