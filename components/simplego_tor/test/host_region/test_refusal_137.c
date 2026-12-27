/**
 * test_refusal_137.c - #137 host test: the region's refusal rule with #136's
 * figures (sg_tor_arena.c on ESP-IDF 6.1.1's heap).
 *
 *  A: #136's C: a request of 244,116 B with the region's largest free block
 *     249,856 B (and the region's free part far above the 256 KiB reserve):
 *     served in the region; nothing refused, nothing outside, no stop;
 *  B: TLSF's class miss: the only block that would hold the request is in the
 *     request's own size class (tlsf.c mapping_search rounds up): refused by the
 *     heap, served outside and counted (refusal row), but no stop (BLOCKED 6
 *     only for a real shortage);
 *  C: a real shortage (no block holds it): refused, outside, the start stops
 *     (sgtor_region_short counts it) as before.
 *  #153 (Phone 19z5's false BLOCKED 6): a large request (1 MiB or more: never
 *  served outside) refused while the region holds its bytes and the reserve
 *  in total is a failed request (the caller returns an error, Arti retries),
 *  not a stop (D); refused with no room in total it stops as before (E).
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_heap_caps_init.h"
#include "heap_private.h"
#include "simplego_tor_start.h"

uintptr_t host_psram_lo, host_psram_hi;
extern void *sgtor_heap_alloc(size_t bytes, size_t align);
extern void sgtor_heap_free(void *p);
extern size_t sgtor_region_short(void);
extern size_t sgtor_region_refusal(int64_t out[4]);
extern size_t sgtor_region_free_top(uint32_t *out, size_t max);
extern size_t sgtor_region_transient(void);
extern size_t sgtor_region_free(void);

#define INTERNAL_LEN (512u * 1024u)
#define PSRAM_LEN (16u * 1024u * 1024u)
#define REGION_LEN (8000000u)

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


static size_t largest(void) { return heap_caps_get_largest_free_block(MALLOC_CAP_PID7); }
static size_t region_free(void) { return heap_caps_get_free_size(MALLOC_CAP_PID7); }

/* Leave one hole of `hole` requested bytes and `spare` bytes free in small
 * blocks; everything else of the region taken (by the test, not by Tor). */
static void *taken[200000];
static int ntaken;
static void layout(size_t hole, size_t spare)
{
    for (int i = 0; i < ntaken; i++) if (taken[i]) heap_caps_free(taken[i]);
    ntaken = 0;
    void *h = heap_caps_malloc(hole, MALLOC_CAP_PID7);
    CHECK(h != NULL, "hole block");
    void *p;
    while (ntaken < 200000 && (p = heap_caps_malloc(16384, MALLOC_CAP_PID7))) taken[ntaken++] = p;
    while (ntaken < 200000 && (p = heap_caps_malloc(512, MALLOC_CAP_PID7))) taken[ntaken++] = p;
    /* the spare: every other 16 KiB block (its neighbours stay taken: holes
     * of 16 KiB that do not merge) */
    size_t freed = 0;
    for (int i = 1; i + 1 < ntaken && freed < spare; i += 2) {
        if (heap_caps_get_allocated_size(taken[i]) < 16384) break;
        heap_caps_free(taken[i]); taken[i] = NULL; freed += 16384;
    }
    heap_caps_free(h);
}
/* The largest free block's own size (the walk). */
static bool walk_max(walker_heap_into_t heap, walker_block_info_t b, void *user)
{
    (void)heap; size_t *m = user; if (!b.used && b.size > *m) *m = b.size; return true;
}
static size_t largest_raw(void) { size_t m = 0; heap_caps_walk(MALLOC_CAP_PID7, walk_max, &m); return m; }

static void run_case(const char *name, size_t hole, size_t req, bool want_region, bool want_stop)
{
    layout(hole, 600 * 1024);
    size_t lg = largest(), raw = largest_raw(), fr = region_free(), short0 = sgtor_region_short();
    /* #175: the largest free blocks, largest first */
    uint32_t top[24];
    size_t k = sgtor_region_free_top(top, 24);
    CHECK(k == 24 && top[0] == raw, "%s: the largest free block %u of %zu, expected %zu", name, (unsigned)top[0], k, raw);
    for (size_t i = 1; i < k; i++) CHECK(top[i] <= top[i - 1] && top[i] > 0, "%s: free blocks in order (%zu)", name, i);
    CHECK(sgtor_region_free_top(top, 1) == 1 && top[0] == raw, "%s: the largest one alone", name);
    int64_t rf0[4], rf[4];
    sgtor_region_refusal(rf0);
    void *p = sgtor_heap_alloc(req, 0);
    sgtor_region_refusal(rf);
    bool stop = sgtor_region_short() > short0;
    printf("REFUSAL137 {\"case\":\"%s\",\"request\":%zu,\"largest_fit\":%zu,\"largest_raw\":%zu,\"free\":%zu,\"in_region\":%d,\"stop\":%d,\"refusal\":[%lld,%lld,%lld,%lld]}\n",
           name, req, lg, raw, fr, in_region(p), stop, (long long)rf[0], (long long)rf[1], (long long)rf[2], (long long)rf[3]);
    CHECK(p != NULL, "%s: served (never an abort)", name);
    CHECK(in_region(p) == want_region, "%s: in the region %d, expected %d", name, in_region(p), want_region);
    CHECK(stop == want_stop, "%s: stop %d, expected %d", name, stop, want_stop);
    if (!want_region) CHECK(rf[1] == (int64_t)raw && rf[0] == (int64_t)req, "%s: refusal row names the request and the largest block", name);
    if (!want_region && !want_stop) CHECK(rf[2] == rf0[2] + 1 && rf[3] == rf0[3] + 2, "%s: counted as a class miss", name);
    if (want_stop) CHECK(rf[2] == rf0[2], "%s: not a class miss", name);
    sgtor_heap_free(p);
}

/* #153: a large request: null either way; a stop only without room in total. */
static void run_large(const char *name, size_t hole, size_t spare, size_t req, bool want_stop)
{
    layout(hole, spare);
    size_t lg = largest(), fr = sgtor_region_free(), short0 = sgtor_region_short(), tr0 = sgtor_region_transient();
    void *p = sgtor_heap_alloc(req, 0);
    bool stop = sgtor_region_short() > short0;
    size_t tr = sgtor_region_transient() - tr0;
    printf("REFUSAL153 {\"case\":\"%s\",\"request\":%zu,\"largest\":%zu,\"free\":%zu,\"served\":%d,\"stop\":%d,\"transient\":%zu}\n",
           name, req, lg, fr, p != NULL, stop, tr);
    CHECK(lg < req, "%s: the layout leaves no block for the request (%zu)", name, lg);
    CHECK(p == NULL, "%s: a large request is never served outside", name);
    CHECK(stop == want_stop, "%s: stop %d, expected %d", name, stop, want_stop);
    CHECK(tr == (want_stop ? 0u : 1u), "%s: transient %zu", name, tr);
    if (p) sgtor_heap_free(p);
}

int main(void)
{
    boot();
    /* A: #136's C figures. */
    size_t h = 249856 - 8;
    layout(h, 600 * 1024);
    for (int k = 0; k < 64 && largest() < 249856; k++) { h += 4; layout(h, 600 * 1024); }
    for (int k = 0; k < 64 && largest() > 249856; k++) { h -= 4; layout(h, 600 * 1024); }
    CHECK(largest() == 249856, "#136's largest free block (%zu)", largest());
    CHECK(region_free() > 262144, "free part above the reserve (%zu)", region_free());
    run_case("A_136", h, 244116, true, false);
    /* B: the only holding block is in the request's size class. */
    /* B: look for a hole whose block holds the request while TLSF's fit size
     * does not; ESP-IDF 6.1.1's TLSF may never leave one at this size. */
    size_t hb = 0;
    for (size_t t = 244116 - 4096; t <= 244116 + 8192 && !hb; t += 64) {
        layout(t, 600 * 1024);
        if (largest_raw() >= 244116 + 16 && largest() < 244116) hb = t;
    }
    if (hb) run_case("B_class_miss", hb, 244116, false, false);
    else printf("REFUSAL137 {\"case\":\"B_class_miss\",\"producible\":false}\n");
    /* C: no block holds it. */
    run_case("C_shortage", 200000, 244116, false, true);
    /* #153 D: 1.5 MiB asked, largest block about 1.2 MiB, about 3.7 MB free in total. */
    run_large("D_153_fragmented", 1200 * 1024, 2560 * 1024, 1536 * 1024, false);
    /* #153 E: 1.5 MiB asked, about 0.8 MB free in total: a real shortage. */
    run_large("E_153_shortage", 200000, 600 * 1024, 1536 * 1024, true);
    printf("%s test_refusal_137 (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
