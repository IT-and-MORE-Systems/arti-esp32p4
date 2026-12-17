/**
 * test_region_133.c - #133 host tests of sg_tor_arena.c on ESP-IDF 6.1.1's own
 * heap code (as test_region_131.c; run.sh builds it twice: with the large
 * place, CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES = 3 MiB, and without it as the
 * control).
 *
 * 1. large: a Tor-like pattern in an 8,000,000 B region: large requests of the
 *    sizes #132 saw refused (540,676 to 1,201,200 B; at most three live, the
 *    oldest freed) between bursts of small blocks (64 B to 4 KiB, up to 1,500
 *    live, random ones freed). With the place: no request refused, nothing
 *    outside, no small block in the place (large ones fall back to the rest
 *    when the place is short, counted). The
 *    control (no place) prints its refusals and escapes.
 * 1b. fragmented: the region made to fragment as in #132 (see test_fragmented);
 *    refusals with and without the place are printed (not asserted: the place
 *    does not help once the small side is full).
 * 2. foreign: Tor's heap blocks and stacks (made through the wrap, freed with
 *    heap_caps_free as FreeRTOS does) leave the exact figure at 0; a block made
 *    in the region behind Tor's back shows as exactly its size.
 * 3. wipe: after everything is freed the wipe covers both sides of the region.
 *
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
extern void *sgtor_heap_realloc(void *p, size_t bytes);
extern uint32_t sgtor_heap_caps(void);
extern size_t sgtor_region_large_row(int64_t *out, size_t n);
extern size_t sgtor_region_foreign(int64_t out[4]);

#define INTERNAL_LEN (512u * 1024u)
#define PSRAM_LEN (24u * 1024u * 1024u)
#define REGION_LEN 8000000u
#ifndef CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES
#define CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES 0
#endif
#define LARGE CONFIG_SIMPLEGO_TOR_REGION_LARGE_BYTES

static int failures;
#define CHECK(c, ...) do { if (!(c)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static uint8_t *region;
static bool in_region(const void *p) { return p && (const uint8_t *)p >= region && (const uint8_t *)p < region + REGION_LEN; }
static bool in_place(const void *p) { return p && (const uint8_t *)p >= region && (const uint8_t *)p < region + LARGE; }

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

static uint32_t rng = 133;
static uint32_t rnd(void) { rng = rng * 1103515245u + 12345u; return rng >> 8; }

#define SMALL_MAX 1500
static void *small[SMALL_MAX];
static void *big[3];

static void test_large(void)
{
    static const size_t sizes[] = { 540676, 606212, 806320, 549328, 1201200, 551920, 539968, 671760 };
    int large_out_of_place = 0, small_in_place = 0, outside = 0, failed = 0;
    for (int round = 0; round < 400; round++) {
        /* a burst of small blocks; random ones freed */
        for (int k = 0; k < 120; k++) {
            int i = (int)(rnd() % SMALL_MAX);
            if (small[i]) { sgtor_heap_free(small[i]); small[i] = NULL; }
            if (rnd() % 3) {
                size_t sz = 64 + rnd() % 4032;
                small[i] = sgtor_heap_alloc(sz, 0);
                if (!small[i]) failed++;
                else {
                    if (!in_region(small[i])) outside++;
                    if (LARGE && in_place(small[i])) small_in_place++;
                }
            }
        }
        /* one large request; at most three live (the oldest freed) */
        int slot = round % 3;
        if (big[slot]) { sgtor_heap_free(big[slot]); big[slot] = NULL; }
        size_t sz = sizes[round % 8];
        big[slot] = round % 5 == 4 && big[(slot + 1) % 3] ? NULL : sgtor_heap_alloc(sz, 0);
        if (round % 5 == 4 && big[(slot + 1) % 3]) {
            /* a growing vector: realloc the next one to the size */
            void *q = sgtor_heap_realloc(big[(slot + 1) % 3], sz + 65536);
            if (q) big[(slot + 1) % 3] = q; else failed++;
            q = big[(slot + 1) % 3];
            if (!in_region(q)) outside++;
            if (LARGE && !in_place(q)) large_out_of_place++;
            continue;
        }
        if (!big[slot]) { failed++; continue; }
        if (!in_region(big[slot])) outside++;
        if (LARGE && !in_place(big[slot])) large_out_of_place++;
    }
    simplego_tor_region_stats_t s;
    simplego_tor_region_stats(&s);
    int64_t lg[18];
    CHECK(sgtor_region_large_row(lg, 18) == 18, "large row");
    printf("large place %d: refused %zu escaped %zu failed %d outside %d, large out of place %d, small in place %d, "
           "largest free %zu, large live peak %lld, large in small %lld, small in large %lld\n",
           LARGE, s.refused, s.escaped, failed, outside, large_out_of_place, small_in_place, s.largest_free,
           (long long)lg[5], (long long)lg[6], (long long)lg[7]);
    if (LARGE) {
        CHECK(s.refused == 0 && s.escaped == 0 && failed == 0 && outside == 0, "a request refused or outside");
        CHECK(large_out_of_place == lg[6], "large on the small side %d, row %lld", large_out_of_place, (long long)lg[6]);
        CHECK(small_in_place == lg[7], "small blocks in the place %d, row %lld", small_in_place, (long long)lg[7]);
        CHECK(lg[0] == LARGE && lg[9] == 256 * 1024, "place %lld", (long long)lg[0]);
        CHECK(lg[3] >= 2 && lg[4] > 0 && lg[5] >= lg[4], "large live %lld %lld %lld", (long long)lg[3], (long long)lg[4], (long long)lg[5]);
        CHECK(lg[17] != 0, "last large sizes");
    }
}

/* 1b. The fragmentation #132 saw, made on purpose: six large blocks among small
 * ones fill the region; the large ones are freed; a burst of small blocks
 * follows (more than the free tail holds); then the six large requests come
 * again. Without the place the burst splits a freed large hole and one large
 * request finds no block (refused, served outside). With the place the same
 * happens once the small side is full (the burst spills into the place). */
static void test_fragmented(void)
{
    enum { NL = 6, NS = 6000 };
    static void *s[NS];
    void *l[NL];
    int ns = 0;
    simplego_tor_region_stats_t st0;
    simplego_tor_region_stats(&st0);
    for (int k = 0; k < NL; k++) {
        l[k] = sgtor_heap_alloc(600000, 0);
        for (int j = 0; j < 200 && ns < NS; j++) s[ns++] = sgtor_heap_alloc(512 + rnd() % 1536, 0);
    }
    simplego_tor_region_stats_t st;
    for (;;) {
        simplego_tor_region_stats(&st);
        if (st.len - st.used < 450000 || ns >= NS) break;
        s[ns++] = sgtor_heap_alloc(512 + rnd() % 1536, 0);
    }
    for (int k = 0; k < NL; k++) sgtor_heap_free(l[k]);
    size_t burst = 0;
    while (burst < 600000 && ns < NS) { size_t z = 512 + rnd() % 1536; s[ns++] = sgtor_heap_alloc(z, 0); burst += z; }
    simplego_tor_region_stats(&st0);
    int out = 0, failed = 0;
    for (int k = 0; k < NL; k++) {
        l[k] = sgtor_heap_alloc(600000, 0);
        if (!l[k]) failed++; else if (!in_region(l[k])) out++;
    }
    simplego_tor_region_stats(&st);
    size_t refused = st.refused - st0.refused, escaped = st.escaped - st0.escaped;
    printf("fragmented (place %d): small blocks %d, large again: refused %zu, outside %d, failed %d\n", LARGE, ns, refused, out, failed);
    /* Reported, not asserted: with the small side full the burst spills into the
     * place just as it splits a freed hole without one (#133 results, step 1). A
     * request under 1 MiB is never refused to the caller (served outside, counted). */
    CHECK(failed == 0, "a request under 1 MiB returned null");
    for (int k = 0; k < NL; k++) sgtor_heap_free(l[k]);
    for (int i = 0; i < ns; i++) sgtor_heap_free(s[i]);
}

static void test_foreign(void)
{
    int64_t f[4];
    CHECK(sgtor_region_foreign(f) == 4 && f[1] == 1 && f[0] == 0, "foreign %lld exact %lld", (long long)f[0], (long long)f[1]);
    /* Tor's stacks, as FreeRTOS makes and frees them */
    void *st[6];
    for (int i = 0; i < 6; i++) { st[i] = heap_caps_malloc(32768 + 4096u * i, sgtor_heap_caps()); CHECK(in_region(st[i]), "stack"); }
    CHECK(sgtor_region_foreign(f) == 4 && f[1] == 1 && f[0] == 0 && f[3] > 6 * 32768, "with stacks: foreign %lld stacks %lld",
          (long long)f[0], (long long)f[3]);
    for (int i = 0; i < 6; i++) heap_caps_free(st[i]);
    CHECK(sgtor_region_foreign(f) == 4 && f[1] == 1 && f[0] == 0 && f[3] == 0, "stacks freed: foreign %lld stacks %lld",
          (long long)f[0], (long long)f[3]);
    /* a block behind Tor's back (impossible on the device since #131: no code asks for PID7) */
    void *x = heap_caps_malloc(1000, MALLOC_CAP_PID7);
    CHECK(in_region(x), "the test block");
    size_t xs = heap_caps_get_allocated_size(x);
    CHECK(sgtor_region_foreign(f) == 4 && f[1] == 1 && f[0] == (int64_t)xs, "foreign %lld, block %zu", (long long)f[0], xs);
    heap_caps_free(x);
    CHECK(sgtor_region_foreign(f) == 4 && f[0] == 0, "foreign after the free %lld", (long long)f[0]);
}

static void test_wipe(void)
{
    for (int i = 0; i < SMALL_MAX; i++) if (small[i]) { memset(small[i], 0xA5, heap_caps_get_allocated_size(small[i])); sgtor_heap_free(small[i]); small[i] = NULL; }
    for (int i = 0; i < 3; i++) if (big[i]) { memset(big[i], 0xA5, heap_caps_get_allocated_size(big[i])); sgtor_heap_free(big[i]); big[i] = NULL; }
    simplego_tor_region_wipe_t w;
    esp_err_t rc = simplego_tor_region_wipe(&w);
    CHECK(rc == ESP_OK && w.not_wiped == 0 && w.intact == 1 && w.left_blocks == 0, "wipe rc %d not_wiped %zu intact %d left %zu",
          rc, w.not_wiped, w.intact, w.left_blocks);
    /* runs of 8 or more pattern bytes (a heap word may hold 0xA5 by chance) */
    size_t runs = 0, run = 0;
    for (size_t i = 0; i < REGION_LEN; i++) { run = region[i] == 0xA5 ? run + 1 : 0; if (run == 8) runs++; }
    CHECK(runs == 0, "%zu runs of Tor's pattern left", runs);
    void *p = sgtor_heap_alloc(1201200, 0);
    CHECK(p && in_region(p), "usable after the wipe");
    sgtor_heap_free(p);
}

int main(void)
{
    boot();
    test_large();
    test_fragmented();
    test_foreign();
    test_wipe();
    printf("test_region_133 (large place %d): %s (%d failures)\n", LARGE, failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
