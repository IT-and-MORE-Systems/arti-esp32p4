/**
 * test_region_131.c - #131 host tests of sg_tor_arena.c on ESP-IDF 6.1.1's own
 * heap code (heap_caps.c, heap_caps_base.c, multi_heap.c, tlsf.c unchanged;
 * heap_caps_add_region_with_caps taken verbatim from heap_caps_init.c by
 * run.sh). The image links with -Wl,--wrap=heap_caps_malloc; so does this test.
 *
 * Heaps as on the desk board: internal RAM {INTERNAL|DEFAULT|8BIT|32BIT|DMA},
 * the device's PSRAM {SPIRAM|DEFAULT, 0, 8BIT|32BIT} (esp_psram's caps), Tor's
 * region taken from the PSRAM heap and handed to simplego_tor_set_arena().
 *
 * 1. foreign: with every device heap exhausted, no request without Tor's cap
 *    (plain SPIRAM, 8BIT, 32BIT, DEFAULT and their mixes, every allocator call)
 *    lands in the region; the region's free bytes do not move. Control: a heap
 *    with #130's caps is filled by the same requests.
 * 2. own: Tor's heap and stack requests land in the region; PID7 with other
 *    bits than the stack's set is served nowhere.
 * 3. wipe: Tor's data written, most freed, a few kept (statics), moved by
 *    realloc; the wipe leaves no free data byte, keeps the heap intact, the
 *    statics untouched; three more start-like cycles after it work and the next
 *    wipe again leaves nothing.
 * 4. escape: a block of Tor's served outside (region full) is zeroed when freed.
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

/* sg_tor_arena.c's archive side */
extern void *sgtor_heap_alloc(size_t bytes, size_t align);
extern void sgtor_heap_free(void *p);
extern void *sgtor_heap_realloc(void *p, size_t bytes);
extern uint32_t sgtor_heap_caps(void);
extern void sgtor_arena_begin(void);
extern size_t sgtor_region_overhead(int64_t *out, size_t n);
extern size_t sgtor_region_left_sizes(uint32_t *out, size_t max);

#define INTERNAL_LEN (512u * 1024u)
#define PSRAM_LEN (16u * 1024u * 1024u)
#define REGION_LEN (6u * 1024u * 1024u)
#define PAT 0xA5u

static int failures;
#define CHECK(c, ...) do { if (!(c)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static uint8_t *region;

static bool in_region(const void *p) { return p && (const uint8_t *)p >= region && (const uint8_t *)p < region + REGION_LEN; }

/* Boot: the internal heap by hand (heap_caps_add_region_with_caps takes its
 * heap_t from internal RAM), the PSRAM heap through ESP-IDF's call. */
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
    /* The device takes the region from its PSRAM heap at boot (as lab113.c). */
    region = heap_caps_aligned_alloc(16, REGION_LEN, MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT);
    CHECK(region != NULL, "region block");
    CHECK(simplego_tor_set_arena(region, REGION_LEN) == ESP_OK, "set_arena");
}

/* Fill every heap the device can reach until nothing more fits. */
static void exhaust(uint32_t caps)
{
    for (size_t sz = 1u << 20; sz >= 4; sz >>= 1) {
        while (heap_caps_malloc(sz, caps)) {}
    }
}

static void test_foreign(void)
{
    size_t region_free = heap_caps_get_free_size(MALLOC_CAP_PID7);
    static uint8_t ctl[256 * 1024] __attribute__((aligned(16)));
    const uint32_t caps130[3] = { MALLOC_CAP_PID6, 0, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT | MALLOC_CAP_32BIT };
    CHECK(heap_caps_add_region_with_caps(caps130, (intptr_t)ctl, (intptr_t)ctl + sizeof ctl) == ESP_OK, "control heap");
    size_t ctl_len = heap_caps_get_free_size(MALLOC_CAP_PID6);
    exhaust(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT);
    exhaust(MALLOC_CAP_SPIRAM);
    exhaust(MALLOC_CAP_DEFAULT);
    exhaust(MALLOC_CAP_8BIT);
    exhaust(MALLOC_CAP_32BIT);
    CHECK(heap_caps_get_free_size(MALLOC_CAP_PID7) == region_free, "exhausting the device moved the region");
    const uint32_t caps[] = {
        MALLOC_CAP_SPIRAM, MALLOC_CAP_8BIT, MALLOC_CAP_32BIT, MALLOC_CAP_DEFAULT,
        MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT, MALLOC_CAP_SPIRAM | MALLOC_CAP_32BIT,
        MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT | MALLOC_CAP_32BIT, MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT,
        MALLOC_CAP_DEFAULT | MALLOC_CAP_8BIT, MALLOC_CAP_DEFAULT | MALLOC_CAP_32BIT, MALLOC_CAP_INTERNAL,
        MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT, 0,
    };
    const size_t sizes[] = { 1, 16, 100, 4096, 65536, 1u << 20 };
    int tried = 0, landed = 0;
    for (size_t c = 0; c < sizeof caps / sizeof caps[0]; c++) {
        for (size_t s = 0; s < sizeof sizes / sizeof sizes[0]; s++) {
            void *p[7] = {
                heap_caps_malloc(sizes[s], caps[c]),
                heap_caps_calloc(1, sizes[s], caps[c]),
                heap_caps_aligned_alloc(16, sizes[s], caps[c]),
                heap_caps_aligned_calloc(64, 1, sizes[s], caps[c]),
                heap_caps_realloc(NULL, sizes[s], caps[c]),
                heap_caps_malloc_prefer(sizes[s], 2, caps[c], MALLOC_CAP_SPIRAM),
                heap_caps_malloc_default(sizes[s]),
            };
            for (int k = 0; k < 7; k++) {
                tried++;
                if (in_region(p[k])) landed++;
            }
        }
    }
    printf("foreign: %d requests with every device heap full, %d in the region\n", tried, landed);
    CHECK(landed == 0, "%d foreign requests landed in the region", landed);
    CHECK(heap_caps_get_free_size(MALLOC_CAP_PID7) == region_free, "the region's free bytes moved");

    /* Control: a heap registered like #130's region {PIDx, 0, SPIRAM|8BIT|32BIT}
     * before the exhaustion was filled by the device's plain requests. */
    size_t ctl_free = heap_caps_get_free_size(MALLOC_CAP_PID6);
    printf("control (#130's caps): %zu of %zu B left after the device's plain requests\n", ctl_free, ctl_len);
    CHECK(ctl_free < 1024, "control: the test would not see #130's fault");
}

static void test_own(void)
{
    void *a = sgtor_heap_alloc(1000, 0), *b = sgtor_heap_alloc(5000, 64);
    CHECK(in_region(a) && in_region(b), "Tor's heap outside the region");
    /* A thread stack as FreeRTOS asks for it (prvTaskCreateDynamicPinnedToCoreWithCaps). */
    void *st = heap_caps_malloc(16384, sgtor_heap_caps());
    CHECK(in_region(st), "Tor's stack request not served from the region");
    CHECK(sgtor_heap_caps() == (MALLOC_CAP_PID7 | MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT), "stack caps");
    /* PID7 with any other set: nowhere (the region has PID7 only). */
    CHECK(heap_caps_malloc(64, MALLOC_CAP_PID7 | MALLOC_CAP_SPIRAM) == NULL, "PID7|SPIRAM served");
    CHECK(heap_caps_malloc(64, MALLOC_CAP_PID7 | MALLOC_CAP_8BIT | MALLOC_CAP_32BIT) == NULL, "PID7|8BIT|32BIT served");
    sgtor_heap_free(a);
    sgtor_heap_free(b);
    heap_caps_free(st);
}

/* Independent check: no 4-byte run of Tor's pattern in the region outside the
 * blocks still allocated. */
typedef struct { void *p[64]; size_t n[64]; int k; } keep_t;
static size_t pattern_runs_outside(const keep_t *keep)
{
    size_t runs = 0;
    for (size_t off = 0; off + 4 <= REGION_LEN; off += 4) {
        const uint8_t *q = region + off;
        if (q[0] != PAT || q[1] != PAT || q[2] != PAT || q[3] != PAT) continue;
        bool kept = false;
        for (int i = 0; i < keep->k; i++) {
            if (q >= (uint8_t *)keep->p[i] && q < (uint8_t *)keep->p[i] + keep->n[i]) { kept = true; break; }
        }
        if (!kept) runs++;
    }
    return runs;
}

/* One start-like cycle: many blocks of every size with Tor's data, reallocs,
 * stacks; all freed but the statics. */
static void cycle(keep_t *keep, unsigned seed, bool first)
{
    enum { N = 3000 };
    static void *p[N];
    static size_t n[N];
    srand(seed);
    sgtor_arena_begin();
    for (int i = 0; i < N; i++) {
        n[i] = (size_t)(rand() % 10 == 0 ? 1 + rand() % 8000 : 1 + rand() % 700);
        p[i] = sgtor_heap_alloc(n[i], (rand() % 4 == 0) ? 32 : 0);
        CHECK(in_region(p[i]), "block outside the region");
        memset(p[i], PAT, n[i]);
        if (i % 7 == 3 && i > 0) {   /* grow an earlier one (moves it often) */
            int j = i - 1;
            size_t m = n[j] * 3 + 100;
            void *q = sgtor_heap_realloc(p[j], m);
            CHECK(in_region(q), "realloc outside");
            memset(q, PAT, m);
            p[j] = q; n[j] = m;
        }
    }
    void *stacks[6];
    for (int i = 0; i < 6; i++) { stacks[i] = heap_caps_malloc(32768, sgtor_heap_caps()); memset(stacks[i], PAT, 32768); }
    if (first) {   /* statics: made once, kept for the boot */
        for (int i = 0; i < 5; i++) {
            keep->n[keep->k] = 24 + 100 * (size_t)i;
            keep->p[keep->k] = sgtor_heap_alloc(keep->n[keep->k], 0);
            memset(keep->p[keep->k], PAT, keep->n[keep->k]);
            keep->k++;
        }
    }
    for (int i = 0; i < 6; i++) heap_caps_free(stacks[i]);
    for (int i = N - 1; i >= 0; i--) sgtor_heap_free(p[i]);
}

static void wipe_and_check(const keep_t *keep, const char *tag)
{
    size_t before = pattern_runs_outside(keep);
    simplego_tor_region_wipe_t w;
    esp_err_t rc = simplego_tor_region_wipe(&w);
    size_t after = pattern_runs_outside(keep);
    int64_t o[10] = {0};
    sgtor_region_overhead(o, 10);
    printf("%s: rc %d, wiped %zu B, heap words kept %zu B in %zu free blocks, left %zu blocks %zu B, not wiped %zu, "
           "intact %d; Tor's pattern outside live blocks: %zu runs before, %zu after\n",
           tag, rc, w.wiped, w.metadata_free, w.free_blocks, w.left_blocks, w.left_bytes, w.not_wiped, w.intact, before, after);
    printf("%s: overhead row: len %lld, control+headers %lld, used %lld, Tor's blocks %lld, free %lld, largest %lld, "
           "free blocks %lld, frag %lld/1000, used blocks %lld, wipes %lld\n", tag,
           (long long)o[0], (long long)o[1], (long long)o[2], (long long)o[3], (long long)o[4], (long long)o[5],
           (long long)o[6], (long long)o[7], (long long)o[8], (long long)o[9]);
    CHECK(rc == ESP_OK, "%s: wipe rc %d", tag, rc);
    CHECK(w.not_wiped == 0 && w.intact == 1, "%s: not wiped %zu intact %d", tag, w.not_wiped, w.intact);
    CHECK(before > 0, "%s: the test left no data to wipe", tag);
    CHECK(after == 0, "%s: %zu runs of Tor's data left in free memory", tag, after);
    CHECK(w.left_blocks == (size_t)keep->k, "%s: %zu blocks left, %d statics", tag, w.left_blocks, keep->k);
    uint32_t sz[64];
    size_t nl = sgtor_region_left_sizes(sz, 64), sum = 0;
    for (size_t i = 0; i < nl && i < 64; i++) sum += sz[i];
    CHECK(nl == (size_t)keep->k && sum == w.left_bytes, "%s: left sizes %zu blocks %zu B", tag, nl, sum);
    for (int i = 0; i < keep->k; i++) {
        const uint8_t *q = keep->p[i];
        for (size_t b = 0; b < keep->n[i]; b++) if (q[b] != PAT) { CHECK(0, "%s: static %d touched", tag, i); break; }
    }
    CHECK(w.wiped + w.metadata_free + w.left_bytes <= REGION_LEN, "%s: sums", tag);
    CHECK(heap_caps_check_integrity(MALLOC_CAP_PID7, true), "%s: integrity", tag);
}

static void test_wipe(void)
{
    static keep_t keep;
    cycle(&keep, 131, true);
    wipe_and_check(&keep, "wipe 1");
    /* The region is usable for the next starts: full cycles, then a wipe each. */
    for (unsigned s = 0; s < 3; s++) {
        cycle(&keep, 1310 + s, false);
        char tag[16];
        snprintf(tag, sizeof tag, "wipe %u", s + 2);
        wipe_and_check(&keep, tag);
    }
    /* Nearly all of the region in one block after the wipes. */
    size_t largest = heap_caps_get_largest_free_block(MALLOC_CAP_PID7);
    void *big = sgtor_heap_alloc(largest - 64, 0);
    CHECK(in_region(big), "the largest block after the wipes");
    sgtor_heap_free(big);
    printf("after the wipes: largest free block %zu of %u B\n", largest, REGION_LEN);
}

/* An escape: region full, a small request of Tor's served outside; freed, it
 * must be zero (apart from the device heap's own words). Runs before the
 * device heaps are exhausted. */
static void test_escape(void)
{
    void *fill[4096];
    int n = 0;
    for (size_t sz = 1u << 20; sz >= 64 && n < 4096; sz >>= 1) {
        void *p;
        while (n < 4096 && (p = heap_caps_malloc(sz, MALLOC_CAP_PID7))) fill[n++] = p;   /* not counted as Tor's */
    }
    uint8_t *e = sgtor_heap_alloc(4000, 0);
    CHECK(e && !in_region(e) && esp_ptr_external_ram(e), "the escape is not in the device's PSRAM");
    simplego_tor_region_stats_t s;
    simplego_tor_region_stats(&s);
    CHECK(s.escaped == 1 && s.escaped_live > 0, "escape not counted");
    memset(e, PAT, 4000);
    sgtor_heap_free(e);
    size_t left = 0;
    for (size_t i = 2 * sizeof(void *); i + sizeof(void *) < 4000; i++) if (e[i] == PAT) left++;
    printf("escape: served outside, freed; %zu bytes of Tor's data left there\n", left);
    CHECK(left == 0, "escaped block not zeroed: %zu", left);
    simplego_tor_region_stats(&s);
    CHECK(s.escaped_live == 0, "escaped_live %zu", s.escaped_live);
    for (int i = 0; i < n; i++) heap_caps_free(fill[i]);
}

int main(void)
{
    setvbuf(stdout, NULL, _IONBF, 0);
    boot();
    test_own();
    test_escape();
    test_wipe();
    test_foreign();   /* last: it exhausts the device's heaps */
    printf("%s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
