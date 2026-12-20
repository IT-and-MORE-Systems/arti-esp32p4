/**
 * test_need_154_region.c - #154: simplego_tor_need() on ESP-IDF 6.1.1's own
 * heap code (as test_region_131.c), the region 8,000,000 B as on the Phone.
 * 1. No region yet: region = 0, ESP_ERR_INVALID_STATE (the device's own rule).
 * 2. Phone comm-054: the region set, the device's PSRAM outside it nearly
 *    exhausted (under 64 KB free): a cold and a warm start are admitted; the
 *    consensus download of a running start is admitted.
 * 3. A real shortage of the region blocks: 1.5 MB still held at a start (an
 *    earlier start's bytes), and no free block of 1 MiB for a start.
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

#define INTERNAL_LEN (512u * 1024u)
#define PSRAM_LEN (20u * 1024u * 1024u)
#define REGION_LEN 8000000u

static int failures, checks;
#define CHECK(c, ...) do { checks++; if (!(c)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static heap_t internal_heap;
static uint8_t *region;

static void report(const char *what, const simplego_tor_need_t *n)
{
    printf("NEED154 %s: region %u met %u need %u have %u short %u block %u largest %u\n", what, n->region, n->met,
           (unsigned)n->need, (unsigned)n->have, (unsigned)n->short_by, (unsigned)n->block_need, (unsigned)n->largest);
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

    /* 1 */
    simplego_tor_need_t n;
    CHECK(simplego_tor_need(SG_TOR_NEED_COLD, false, &n) == ESP_ERR_INVALID_STATE && n.region == 0 && !n.met,
          "no region: the device's own rule");
    CHECK(simplego_tor_need(4, false, &n) == ESP_ERR_INVALID_ARG, "unknown kind");

    region = heap_caps_aligned_alloc(16, REGION_LEN, MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT);
    CHECK(region != NULL, "region block");
    CHECK(simplego_tor_set_arena(region, REGION_LEN) == ESP_OK, "set_arena");

    /* 2: the device's PSRAM outside the region nearly gone */
    for (size_t sz = 1u << 20; sz >= 4096; sz >>= 1) {
        while (heap_caps_malloc(sz, MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT)) {}
    }
    size_t outside = heap_caps_get_free_size(MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT);
    printf("NEED154 device PSRAM free outside the region: %u B\n", (unsigned)outside);
    CHECK(outside < 64 * 1024, "the device's PSRAM should be low (%u)", (unsigned)outside);
    CHECK(simplego_tor_need(SG_TOR_NEED_COLD, false, &n) == ESP_OK, "cold rc");
    report("cold start", &n);
    CHECK(n.region == 1 && n.met && n.short_by == 0 && n.len == REGION_LEN, "a cold start must be admitted");
    CHECK(simplego_tor_need(SG_TOR_NEED_WARM, false, &n) == ESP_OK && n.met, "a warm start must be admitted");
    /* a running start holds 3 MB of the region (its consensus download begins) */
    void *held[3];
    for (int i = 0; i < 3; i++) held[i] = sgtor_heap_alloc(1000000, 0);
    CHECK(held[0] && held[1] && held[2], "Tor's blocks in the region");
    CHECK(simplego_tor_need(SG_TOR_NEED_COLD, true, &n) == ESP_OK, "download rc");
    report("consensus download, running", &n);
    CHECK(n.met, "the running start's consensus download must be admitted");
    CHECK(simplego_tor_need(SG_TOR_NEED_REFRESH, true, &n) == ESP_OK && n.met, "a refresh must be admitted");

    /* 3: the same 3 MB still held at a new start: short */
    CHECK(simplego_tor_need(SG_TOR_NEED_COLD, false, &n) == ESP_OK, "held rc");
    report("start with 3 MB held", &n);
    CHECK(!n.met && n.short_by > 2000000, "a start in a region holding 3 MB must be blocked");
    for (int i = 0; i < 3; i++) sgtor_heap_free(held[i]);
    /* bytes enough, no 1 MiB block: 600 KB pieces with 64 KB holes kept apart */
    void *piece[64];
    int np = 0;
    while (np < 64) { void *p = sgtor_heap_alloc(600000, 0); if (!p) break; piece[np++] = p; }
    void *keep[64];
    int nk = 0;
    for (int i = 0; i < np; i += 2) { sgtor_heap_free(piece[i]); keep[nk++] = sgtor_heap_alloc(536000, 0); }
    CHECK(simplego_tor_need(SG_TOR_NEED_WARM, false, &n) == ESP_OK, "frag rc");
    report("start, region in pieces", &n);
    CHECK(!n.met && n.largest < n.block_need, "a start without a 1 MiB block must be blocked");
    (void)keep;

    printf("test_need_154_region: %d checks, %s (%d failures)\n", checks, failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
