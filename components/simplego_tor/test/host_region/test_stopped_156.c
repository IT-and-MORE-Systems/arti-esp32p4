/**
 * test_stopped_156.c - #156: simplego_tor_stopped() and the wipe's refusal on
 * ESP-IDF 6.1.1's own heap code (as test_need_154_region.c), region 8,000,000 B.
 * The Rust side's answer is a probe the service registers at init
 * (sgtor_set_stopped_probe); here a fake one plays it. The host has no
 * FreeRTOS task list (the board adds Tor's tasks: SG_TOR_RUN_TASKS).
 * 1. No probe (no service yet): stopped.
 * 2. The session, Tor threads, directory work running: not stopped, each bit
 *    and count reported; the wipe refuses (ESP_ERR_INVALID_STATE), wipes nothing.
 * 3. Everything ended: stopped (ESP_OK); the wipe runs and checks out.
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
#include "simplego_tor_start.h"

uintptr_t host_psram_lo, host_psram_hi;
extern void *sgtor_heap_alloc(size_t bytes, size_t align);
extern void sgtor_heap_free(void *p);
extern void sgtor_set_stopped_probe(uint32_t (*f)(uint32_t *out, size_t n));

#define INTERNAL_LEN (512u * 1024u)
#define PSRAM_LEN (20u * 1024u * 1024u)
#define REGION_LEN 8000000u

static int failures, checks;
#define CHECK(c, ...) do { checks++; if (!(c)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static heap_t internal_heap;
static uint32_t fake_bits, fake_threads, fake_work;
static uint32_t fake_probe(uint32_t *out, size_t n)
{
    uint32_t v[3] = { fake_threads, fake_work, 0 };
    for (size_t i = 0; out && i < n && i < 3; i++) out[i] = v[i];
    return fake_bits;
}

int main(void)
{
    setvbuf(stdout, NULL, _IONBF, 0);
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
    uint8_t *region = heap_caps_aligned_alloc(16, REGION_LEN, MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT);
    CHECK(region != NULL && simplego_tor_set_arena(region, REGION_LEN) == ESP_OK, "set_arena");

    simplego_tor_stopped_t s;
    CHECK(simplego_tor_stopped(NULL) == ESP_ERR_INVALID_ARG, "null");
    /* 1 */
    CHECK(simplego_tor_stopped(&s) == ESP_OK && s.stopped == 1 && s.running == 0, "no service yet: stopped");

    /* Tor's data in the region, then freed (a stop): the wipe would clear it */
    void *b = sgtor_heap_alloc(100000, 0);
    memset(b, 0x5a, 100000);
    sgtor_heap_free(b);

    /* 2 */
    sgtor_set_stopped_probe(fake_probe);
    const uint32_t cases[][3] = {
        { SG_TOR_RUN_SESSION | SG_TOR_RUN_THREADS, 3, 0 },  /* the stop has not returned */
        { SG_TOR_RUN_THREADS | SG_TOR_RUN_DIR_WORK, 1, 1 }, /* a save's thread at its last chunk */
        { SG_TOR_RUN_THREADS, 1, 0 },                       /* a blocking thread the runtime left */
        { SG_TOR_RUN_DIR_WORK, 0, 1 },
    };
    for (unsigned i = 0; i < sizeof cases / sizeof cases[0]; i++) {
        fake_bits = cases[i][0]; fake_threads = cases[i][1]; fake_work = cases[i][2];
        CHECK(simplego_tor_stopped(&s) == ESP_ERR_INVALID_STATE, "case %u: running", i);
        CHECK(s.stopped == 0 && s.running == fake_bits && s.threads == fake_threads && s.dir_work == fake_work,
              "case %u: stopped %d running %u threads %u work %u", i, s.stopped, (unsigned)s.running, (unsigned)s.threads, (unsigned)s.dir_work);
        simplego_tor_region_wipe_t w;
        CHECK(simplego_tor_region_wipe(&w) == ESP_ERR_INVALID_STATE && w.wiped == 0, "case %u: the wipe refuses", i);
    }
    /* 3 */
    fake_bits = 0; fake_threads = 0; fake_work = 0;
    CHECK(simplego_tor_stopped(&s) == ESP_OK && s.stopped == 1 && s.running == 0 && s.tasks == 0, "all ended: stopped");
    simplego_tor_region_wipe_t w;
    esp_err_t rc = simplego_tor_region_wipe(&w);
    printf("STOPPED156 wipe after the signal: rc %d wiped %u not_wiped %u intact %d\n", rc, (unsigned)w.wiped, (unsigned)w.not_wiped, w.intact);
    CHECK(rc == ESP_OK && w.wiped > 7000000 && w.not_wiped == 0 && w.intact == 1, "the wipe runs after the signal");

    printf("STOPPED156 %d checks, %d failures: %s\n", checks, failures, failures ? "FAIL" : "PASS");
    return failures ? 1 : 0;
}
