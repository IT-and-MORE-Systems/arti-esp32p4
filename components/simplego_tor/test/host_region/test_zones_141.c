/**
 * test_zones_141.c - #141 host tests of sg_tor_arena.c on ESP-IDF 6.1.1's own
 * heap code (as test_region_133.c). run.sh builds it once per layout:
 *   one zone (#131's region), and two zones (CONFIG_SIMPLEGO_TOR_ZONES_141,
 *   large zone CONFIG_SIMPLEGO_TOR_ZONE_LARGE_BYTES, threshold
 *   CONFIG_SIMPLEGO_TOR_ZONE_MIN_BYTES), each with the caller tags on.
 *
 * 1. replay: #140's B (cold start under load) and C (refresh under load, same
 *    boot) as an allocation trace in an 8,000,000 B region. Sizes, counts and
 *    order come from #140's rows (docs/engineering/141-zones-tags-leak-results.md,
 *    section 3): Tor's thread stacks; the cold body's page window (64 KiB
 *    pages, 512 cache slots of 4 KiB, 2 MiB) with the parse objects of the
 *    consensus among them; the netdir's 81,920 B row chunks and 16 to 64 KiB
 *    blocks; twelve microdescriptor batches (x-zstd 262,144 B, x-tor-lzma
 *    pieces of 64 KiB, the md text about 450 KB read whole); the save's index
 *    chunks of 65,536 B (at most 7 live); the steady state (about 3,900 small
 *    blocks, 0.44 MB, plus the netdir); C: the refresh diff through the same
 *    window, about 1 MB of new row chunks, and the save's 65,536 B chunks again.
 *    The figures printed: requests of 65,536 B refused (and escaped) in C's
 *    save, the region's free bytes and largest free block at the first refusal.
 *    One zone must show C's refusals with more than 0.5 MB free; two zones must
 *    serve every 65,536 B request in the region.
 * 2. zones: thresholds and fallbacks counted; stacks in the small zone; the
 *    wipe covers both zones; foreign stays 0 (two-zone builds).
 * 3. tags: the scan picks code addresses from a stack (fake code range), a
 *    request of 64 KiB or more gets a site with size and lifetime; the owner of
 *    the largest live block; the leftover table reports the blocks made since
 *    the start that are still there after a "stop", grouped by caller.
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
int64_t host_time_us;
uintptr_t sgtor_host_code_lo, sgtor_host_code_hi;
const uintptr_t *sgtor_host_stack_lo, *sgtor_host_stack_hi;

extern void *sgtor_heap_alloc(size_t bytes, size_t align);
extern void sgtor_heap_free(void *p);
extern void *sgtor_heap_realloc(void *p, size_t bytes);
extern void sgtor_arena_begin(void);
extern size_t sgtor_region_zones(int64_t *out, size_t n);
extern size_t sgtor_region_foreign(int64_t out[4]);
extern size_t sgtor_tag_scan_words(const uintptr_t *w, size_t n, uint32_t *out, size_t want);
typedef struct {
    uint32_t a[6];
    char task[12];
    uint32_t n, live, max_size, max_life_ms, last_life_ms, last_size, bytes_kib, changed;
} sgtor_tag_site_t;
extern size_t sgtor_tag_site(unsigned i, sgtor_tag_site_t *out, bool mark);
extern size_t sgtor_tag_owner(int64_t *out, size_t n);
typedef struct { uint32_t a[4]; uint32_t n, bytes, min, max; } sgtor_leak_group_t;
extern size_t sgtor_leak_groups(sgtor_leak_group_t *out, size_t max, uint32_t *total, uint32_t *bytes);
/* #145: activity labels */
typedef struct { uint32_t req, kib, live_n, live_b, peak_b, at_peak_b, refused, refused_max, req_max, at_peak_n, at_peak_cls[4]; } sgtor_label_row_t;
extern uint8_t sgtor_label_set(uint8_t a);
extern int sgtor_label_row(unsigned a, sgtor_label_row_t *out);
extern size_t sgtor_label_refusals(uint32_t *out, size_t max, uint32_t misc[3]);
#ifndef CONFIG_SIMPLEGO_TOR_LABELS_145
#define CONFIG_SIMPLEGO_TOR_LABELS_145 0
#endif
#ifndef CONFIG_SIMPLEGO_TOR_TAGS_141
#define CONFIG_SIMPLEGO_TOR_TAGS_141 0
#endif
enum { L_NONE, L_DOWNLOAD, L_DECODE, L_PARSE, L_NETDIR_BUILD, L_REFRESH_APPLY, L_NETDIR_SWAP, L_SAVE, L_COMPACT, L_STORE, L_CIRCUIT,
       L_START, L_IDLE };
static const char *const act_name[16] = { "none", "download", "decode", "parse", "netdir_build", "refresh_apply", "netdir_swap",
                                          "save", "compact", "store", "circuit", "start", "idle", "13", "14", "15" };

#define INTERNAL_LEN (512u * 1024u)
#define PSRAM_LEN (24u * 1024u * 1024u)
#define REGION_LEN 8000000u
#ifndef CONFIG_SIMPLEGO_TOR_ZONES_141
#define CONFIG_SIMPLEGO_TOR_ZONES_141 0
#endif
#ifndef CONFIG_SIMPLEGO_TOR_ZONE_LARGE_BYTES
#define CONFIG_SIMPLEGO_TOR_ZONE_LARGE_BYTES 5500000
#endif
#ifndef CONFIG_SIMPLEGO_TOR_ZONE_MIN_BYTES
#define CONFIG_SIMPLEGO_TOR_ZONE_MIN_BYTES 65536
#endif
#define ZONES CONFIG_SIMPLEGO_TOR_ZONES_141
#ifndef KEEP_COLD
#define KEEP_COLD 20
#endif
#ifndef KEEP_NETDIR
#define KEEP_NETDIR 200
#endif
#ifndef KEEP_MD
#define KEEP_MD 250
#endif
#ifndef MD_MIDS
#define MD_MIDS 2
#endif
#ifndef NETDIR_CHUNKS
#define NETDIR_CHUNKS 30
#endif
#ifndef NETDIR_MIDS
#define NETDIR_MIDS 60
#endif
#ifndef C_SLOTS
#define C_SLOTS 200
#endif
#ifndef C_PARSE
#define C_PARSE 1500
#endif
#ifndef C_CHUNKS
#define C_CHUNKS 12
#endif
#define STACK_CAPS (MALLOC_CAP_PID7 | MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)

static int failures;
#define CHECK(c, ...) do { if (!(c)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static uint8_t *region;
static bool in_region(const void *p) { return p && (const uint8_t *)p >= region && (const uint8_t *)p < region + REGION_LEN; }
static bool in_large(const void *p) { return ZONES && p && (const uint8_t *)p >= region && (const uint8_t *)p < region + CONFIG_SIMPLEGO_TOR_ZONE_LARGE_BYTES; }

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

#ifndef SEED
#define SEED 141
#endif
static uint32_t rng = SEED;
/* calibration: "base" (#140 B steady: 30 row chunks, 84 blocks of 16 to 40 KB) or "heavy" (45 row chunks, 36 such
 * blocks): #140 does not tell how its 110 blocks of 16 KiB or more split (caller tags on r141a will). */
static uint32_t rng_seed = SEED;
static bool heavy;
/* the save's chunk (p4-tor dirflash.rs CHUNK: 64 KiB before #142, 16 KiB since #142b); arg "chunk=N" replays another */
static size_t save_chunk = 65536;
/* #142: the page window's pages and the md decode pieces (lzma-rs lab OUT_PAGE / PIECE, 64 KiB before #142);
 * arg "piece=N" replays a smaller one; arg "r142" asserts no refusal at all (B and C). */
static size_t piece = 65536;
static bool r142;
/* #145: r145 = #143's C (r142b: save chunk 16 KiB, pieces 32 KiB) with labels
 * and the requests #143 refused (36,864 B, two live per save round); gate = the
 * save starts only after the old directory is released and the region has
 * room (p4-tor warm::save_gate_145: free >= 256 KiB + 768 KiB, largest >= 128 KiB). */
static bool r145, gate145, fix145;
static size_t page145 = 36864;
/* #145's code changes (fix145): consensus rows in chunks of 30,720 B (81,920 B
 * before); the per-relay indexes (two sorted indexes and their sort vectors,
 * the microdescriptor map: 36,864 B each for 9,216 relays; the ed25519 index
 * 65,536 B) and the compact export's 110,592 B table in pieces of 16 KiB or less. */
static size_t rowchunk = 81920;

static bool in_c;
static size_t c_live, c_peak, c_refused_page;
static sgtor_label_row_t c_at_peak[16];
static int netdir_chunks = NETDIR_CHUNKS, netdir_mids = NETDIR_MIDS, md_mids = MD_MIDS;
static uint32_t rnd(void) { rng = rng * 1103515245u + 12345u; return rng >> 8; }
static size_t pick(size_t lo, size_t hi) { return lo + rnd() % (hi - lo + 1); }

/* ---- the trace's bookkeeping ---- */
#define POOL 20000
typedef struct { void *p; size_t n; } blk_t;
typedef struct { blk_t b[POOL]; int n; } pool_t;
static pool_t smalls_long, smalls_tmp, parse, slots, chunks, mids, stacks;
static size_t refused_64k, asked_64k, escaped_64k;
static size_t first_free, first_largest;
static bool in_c_save;
/* #153: a refresh right after a cold start's READY (Phone 19z5: 37 s after
 * READY, before the start's save; region peak 7.40 MB, largest free 71 KB, one
 * refusal). "r153": the start's last `inflight_batches` microdescriptor batches
 * are still in flight when the refresh begins (their pieces, md text and the
 * transient blocks of the directory build stay live), the start's save has not
 * run, the steady state is not reached. "hold": #153's fix, the refresh waits
 * until the start's work is released (tor-dirmgr lab::START_WORK): the batches
 * are done and the start's save ran, then the refresh. */
static bool r153, hold153;
static int inflight_batches;
static pool_t inflight;

/* #142: the sizes of every request the region did not hold (any phase), for the REPLAY line */
static size_t miss_size[4], miss_n[4];
static void *A(size_t n)
{
    void *p = sgtor_heap_alloc(n, 0);
    host_time_us += 50;
    if (in_c && in_region(p)) {
        c_live += heap_caps_get_allocated_size(p);
        if (c_live > c_peak) {
            c_peak = c_live;
            for (unsigned a = 0; a < 16; a++) sgtor_label_row(a, &c_at_peak[a]);
        }
    }
    if (in_c && n == page145 && !in_region(p)) c_refused_page++;
    if (!in_region(p)) {
        for (int i = 0; i < 4; i++) {
            if (miss_size[i] == n || !miss_size[i]) { miss_size[i] = n; miss_n[i]++; break; }
        }
    }
    if (n == save_chunk && in_c_save) {
        asked_64k++;
        if (!in_region(p)) {
            if (!refused_64k) {
                simplego_tor_region_stats_t s;
                simplego_tor_region_stats(&s);
                first_free = s.len - s.used;
                first_largest = s.largest_free;
            }
            refused_64k++;
            if (p) escaped_64k++;
        }
    }
    return p;
}
static void put(pool_t *q, void *p, size_t n) { if (p && q->n < POOL) { q->b[q->n].p = p; q->b[q->n].n = n; q->n++; } }
/* #153: the blocks of `q` stay live (moved to `to`) */
static void keep_all(pool_t *to, pool_t *q) { for (int i = 0; i < q->n; i++) put(to, q->b[i].p, q->b[i].n); q->n = 0; }
static pool_t newidx;
/* one per-relay table of `n` bytes: whole, or in 16 KiB pieces with fix145 */
static void table(pool_t *q, size_t n)
{
    if (!fix145) { put(q, A(n), n); return; }
    while (n) { size_t k = n < 16384 ? n : 16384; put(q, A(k), k); n -= k; }
}
static void drop_at(pool_t *q, int i)
{
    if (in_c && in_region(q->b[i].p)) { size_t z = heap_caps_get_allocated_size(q->b[i].p); c_live = c_live > z ? c_live - z : 0; }
    sgtor_heap_free(q->b[i].p); q->b[i] = q->b[--q->n]; host_time_us += 20;
}
static void drop_random(pool_t *q, int k) { while (k-- > 0 && q->n) drop_at(q, (int)(rnd() % (unsigned)q->n)); }
static void drop_all(pool_t *q) { while (q->n) drop_at(q, q->n - 1); }
static size_t pool_bytes(const pool_t *q) { size_t t = 0; for (int i = 0; i < q->n; i++) t += q->b[i].n; return t; }
/* Tor's small objects: mostly 12 to 120 B, some to 600 B (#140's leftovers and
 * the steady state: 3,887 blocks, 0.44 MB, 113 B on average). */
static size_t small_size(void) { uint32_t r = rnd() % 100; return r < 70 ? pick(12, 120) : r < 95 ? pick(120, 400) : pick(400, 1200); }
/* `n` small requests: each kept for good with probability keep/1000, else
 * transient (freed a few steps later). */
static void smalls(int n, int keep)
{
    for (int i = 0; i < n; i++) {
        size_t sz = small_size();
        void *p = A(sz);
        if ((int)(rnd() % 1000) < keep) put(&smalls_long, p, sz); else put(&smalls_tmp, p, sz);
        if (smalls_tmp.n > 400) drop_random(&smalls_tmp, 2);
    }
}
static void *stack(size_t n) { void *p = heap_caps_malloc(n, STACK_CAPS); put(&stacks, p, n); return p; }

static void phase_base(void)
{
    sgtor_label_set(L_START);
    /* Tor's threads (#133 sizes; the runtime's 200 KiB) and the start's objects */
    stack(20480); stack(36864); stack(36864); stack(204800); stack(49152); stack(49152); stack(49152); stack(32768);
    smalls(3000, 300);
}
/* B's cold consensus (#140 B rows 49 to 138 s): the page window (3 x 64 KiB
 * pages, 512 x 4 KiB cache slots) with the stream's blocks of 20 to 40 KB and
 * the parse objects among them. */
static void phase_cold_body(int slots_n, int parse_n)
{
    pool_t pages = {0};
    sgtor_label_set(L_DECODE);
    for (int i = 0; i < 3; i++) put(&pages, A(piece), piece);
    static const size_t mid[] = { 38880, 38880, 38880, 25600, 22393, 20992 };
    for (int i = 0; i < 6; i++) put(&mids, A(mid[i]), mid[i]);
    for (int i = 0; i < slots_n; i++) {
        put(&slots, A(4096), 4096);
        smalls(4, KEEP_COLD);
        sgtor_label_set(L_PARSE);
        for (int k = 0; k < parse_n / slots_n; k++) { size_t sz = pick(60, 360); put(&parse, A(sz), sz); }
        sgtor_label_set(L_DECODE);
    }
    drop_all(&slots);
    drop_all(&pages);
}
/* The directory after the body (#140 B 138 to 534 s: the body's blocks are
 * gone at 138 s, 1.44 MB used; then the netdir and the microdescriptors grow
 * together to 132 blocks of 16 KiB or more, 5.71 MB): per microdescriptor
 * batch an x-zstd one-shot of 262,144 B or x-tor-lzma pieces of 64 KiB, the md
 * text (about 450 KB) read whole, Tor's small objects (part kept), row chunks
 * of 81,920 B and blocks of 16 to 40 KB that stay, and transient blocks of
 * 16 to 64 KB (the 21 blocks of 1.3 MB freed after the peak). */
static void phase_dir(int batches)
{
    pool_t later = {0};
    for (int b = 0; b < batches; b++) {
        pool_t tmp = {0};
        sgtor_label_set(L_DECODE);
        if (b % 3 == 0) put(&tmp, A(262144), 262144);
        else for (size_t i = 0; i < 4 * 65536 / piece; i++) put(&tmp, A(piece), piece);
        smalls(150, 60);
        size_t text = pick(452624, 459400);
        sgtor_label_set(L_PARSE);
        put(&tmp, A(text), text);
        smalls(400, KEEP_MD);
        sgtor_label_set(L_NETDIR_BUILD);
        for (int i = 0; i < netdir_chunks / batches + (b < netdir_chunks % batches); i++) {
            for (size_t k = 0; k < 81920 / rowchunk; k++) put(&chunks, A(rowchunk), rowchunk);
            if (81920 % rowchunk) put(&chunks, A(81920 % rowchunk), 81920 % rowchunk);
            smalls(60, KEEP_NETDIR);
        }
        for (int i = 0; i < netdir_mids / batches + md_mids; i++) {
            size_t sz = pick(16384, 40000);
            put(&mids, A(sz), sz);
            smalls(20, KEEP_NETDIR);
        }
        for (int i = 0; i < 2; i++) { size_t sz = pick(16384, 64000); put(&later, A(sz), sz); }
        sgtor_label_set(L_CIRCUIT);
        if (b == 7) put(&tmp, A(671744), 671744);
        if (b >= batches - inflight_batches) keep_all(&inflight, &tmp); else drop_all(&tmp);
        smalls(100, 30);
    }
    if (inflight_batches) keep_all(&inflight, &later); else drop_all(&later);
}
/* The save: index chunks of 65,536 B (at most 7 live, #140 C's rust_outside
 * 412,948 B / 11 blocks), placements and rows among them. */
static void phase_save(int rounds)
{
    uint8_t was = sgtor_label_set(L_SAVE);
    for (int r = 0; r < rounds; r++) {
        pool_t idx = {0};
        for (int i = 0; i < 7; i++) {
            for (size_t k = 0; k < 65536 / save_chunk; k++) put(&idx, A(save_chunk), save_chunk);
            if (r145 && page145 && (i == 1 || i == 5)) put(&idx, A(page145), page145);
            smalls(60, 20);
            if (i == 3) table(&idx, 110592);
        }
        drop_all(&idx);
        smalls(80, 10);
    }
    sgtor_label_set(was);
}
typedef struct { size_t small_n, small_b, big_n, big_b, free_n, free_b, free_big; } zwalk_t;
static bool zwalker(walker_heap_into_t heap, walker_block_info_t b, void *user)
{
    (void)heap;
    zwalk_t *w = user;
    if (b.used) { if (b.size < CONFIG_SIMPLEGO_TOR_ZONE_MIN_BYTES) { w->small_n++; w->small_b += b.size; } else { w->big_n++; w->big_b += b.size; } }
    else { w->free_n++; w->free_b += b.size; if (b.size > w->free_big) w->free_big = b.size; }
    return true;
}
static void show(const char *what)
{
    if (ZONES) {
        zwalk_t l = {0}, m = {0};
        heap_caps_walk(MALLOC_CAP_PID6, zwalker, &l);
        heap_caps_walk(MALLOC_CAP_PID7, zwalker, &m);
        printf("  %-14s large zone: small %zu (%zu B) large %zu (%zu B) free %zu B in %zu, largest %zu | small zone: small %zu (%zu B) "
               "large %zu (%zu B) free %zu B largest %zu\n", what, l.small_n, l.small_b, l.big_n, l.big_b, l.free_b, l.free_n, l.free_big,
               m.small_n, m.small_b, m.big_n, m.big_b, m.free_b, m.free_big);
    }
    simplego_tor_region_stats_t s;
    simplego_tor_region_stats(&s);
    printf("  %-14s used %7zu blocks %5zu largest free %7zu refused %zu | long %d (%zu B) chunks %d mids %d (%zu B)\n", what,
           s.used, s.blocks, s.largest_free, s.refused, smalls_long.n, pool_bytes(&smalls_long), chunks.n, mids.n, pool_bytes(&mids));
}

static void test_replay(void)
{
    simplego_tor_region_stats_t s0;
    simplego_tor_region_stats(&s0);
    phase_base();
    show("base");
    in_c_save = false;
    phase_cold_body(512, 8000);
    show("B cold body");
    drop_all(&parse);
    show("B body gone");
    bool early = r153 && !hold153;
    inflight_batches = early ? 3 : 0;
    phase_dir(12);
    show("B dir");
    if (!early) {
        phase_save(2);
        drop_random(&mids, 6);
    }
    show(early ? "B at READY" : "B steady");
    simplego_tor_region_stats_t s;
    simplego_tor_region_stats(&s);
    size_t b_refused = s.refused;
    /* C: the refresh diff through the same window, new row chunks while the
     * old ones live, then the save. */
    simplego_tor_region_stats(&s);
    c_live = s.used;
    c_peak = 0;
    in_c = true;
    sgtor_label_set(L_REFRESH_APPLY);
    phase_cold_body(C_SLOTS, C_PARSE);
    drop_all(&parse);
    /* the old directory's rows that the new one replaces (as #141's model: C_CHUNKS of 81,920 B) */
    int old_n = C_CHUNKS * (int)((81920 + rowchunk - 1) / rowchunk);
    sgtor_label_set(L_NETDIR_BUILD);
    pool_t newrows = {0};
    for (int i = 0; i < C_CHUNKS; i++) {
        for (size_t k = 0; k < 81920 / rowchunk; k++) put(&newrows, A(rowchunk), rowchunk);
        if (81920 % rowchunk) put(&newrows, A(81920 % rowchunk), 81920 % rowchunk);
        smalls(40, 60);
    }
    if (r145) {
        /* the new directory's per-relay indexes (#143's 36,864 B): each sorted
         * index with its sort vector, the md map, the ed25519 index */
        for (int i = 0; i < 2; i++) { pool_t sortv = {0}; table(&sortv, 36864); table(&newidx, 36864); smalls(20, 0); drop_all(&sortv); }
        table(&newidx, 36864);
        table(&newidx, 65536);
    }
    sgtor_label_set(L_CIRCUIT);
    show("C before save");
    int deferred = 0, dirs_live = 2;
    if (gate145) {
        /* #145: the swap: the new directory in use, the old one's rows go (its
         * last holder lets it go); then the save's gate. */
        sgtor_label_set(L_NETDIR_SWAP);
        for (int i = 0; i < old_n && chunks.n; i++) drop_at(&chunks, 0);
        dirs_live = 1;
        simplego_tor_region_stats_t g;
        simplego_tor_region_stats(&g);
        size_t gfree = g.len - g.used;
        if (!(dirs_live == 1 && gfree >= 256u * 1024u + 768u * 1024u && g.largest_free >= 128u * 1024u)) deferred++;
        printf("  C gate: dirs %d free %zu largest %zu -> %s\n", dirs_live, gfree, g.largest_free, deferred ? "deferred" : "save");
        sgtor_label_set(L_CIRCUIT);
    }
    in_c_save = true;
    if (!deferred) phase_save(4);
    in_c_save = false;
    show("C after save");
    if (!gate145) for (int i = 0; i < old_n && chunks.n; i++) drop_at(&chunks, 0);
    for (int i = 0; i < newrows.n; i++) put(&chunks, newrows.b[i].p, newrows.b[i].n);
    newrows.n = 0;
    in_c = false;
    size_t inflight_b = pool_bytes(&inflight);
    drop_all(&inflight);
    simplego_tor_region_stats(&s);
    int64_t z[12] = {0};
    sgtor_region_zones(z, 12);
    printf("  C: save chunks asked %zu, refused %zu, escaped %zu; first refusal at free %zu, largest free %zu; "
           "region peak %zu; zones [on %lld, large %lld, small %lld, min %lld, large in small %lld, small in large %lld, "
           "stacks in large %lld]\n",
           asked_64k, refused_64k, escaped_64k, first_free, first_largest, s.peak_since_boot,
           (long long)z[0], (long long)z[1], (long long)z[2], (long long)z[3], (long long)z[8], (long long)z[9], (long long)z[10]);
    printf("REPLAY chunk=%zu piece=%zu seed=%u %s zones=%d large=%d min=%d refused64k=%zu b_refused=%zu refused_all=%zu "
           "peak=%zu\n", save_chunk, piece, rng_seed, heavy ? "heavy" : "base", ZONES, ZONES ? CONFIG_SIMPLEGO_TOR_ZONE_LARGE_BYTES : 0,
           CONFIG_SIMPLEGO_TOR_ZONE_MIN_BYTES, refused_64k, b_refused, (size_t)(s.refused - s0.refused), s.peak_since_boot);
    if (r145) {
        uint32_t log[16], misc[3];
        size_t nl = sgtor_label_refusals(log, 16, misc);
        printf("R145 %s%s seed=%u %s c_peak=%zu refused_all=%zu refused_%zu=%zu deferred=%d labels_lost=%u last_refused=[",
               gate145 ? "gate" : "before", fix145 ? "+fix" : "", rng_seed, heavy ? "heavy" : "base", c_peak, (size_t)(s.refused - s0.refused), page145,
               c_refused_page, deferred, misc[0]);
        for (size_t i = 0; i < nl; i++) printf("%s%u:%s", i ? " " : "", log[i] >> 4, act_name[log[i] & 15u]);
        printf("] at_c_peak=[");
        for (unsigned a = 0, k = 0; a < 16; a++) if (c_at_peak[a].live_b) printf("%s%s:%u", k++ ? " " : "", act_name[a], c_at_peak[a].live_b);
        printf("]\n");
        if (CONFIG_SIMPLEGO_TOR_LABELS_145 && gate145 && fix145 && !(r153 && !hold153)) {   /* #153 early: printed, not asserted */
            CHECK(deferred == 0, "#145: the save's gate after the swap put it off");
            CHECK(s.refused == s0.refused, "#145: %zu refusals with the gate", (size_t)(s.refused - s0.refused));
        }
    }
    if (r153) {
        printf("R153 %s seed=%u %s c_peak=%zu refused_all=%zu peak=%zu inflight_at_c=%zu deferred=%d\n", hold153 ? "hold" : "early",
               rng_seed, heavy ? "heavy" : "base", c_peak, (size_t)(s.refused - s0.refused), s.peak_since_boot, inflight_b, deferred);
        if (hold153) CHECK(s.refused == s0.refused && deferred == 0, "#153: %zu refusals with the hold", (size_t)(s.refused - s0.refused));
    }
    printf("REPLAY misses (size x count):");
    for (int i = 0; i < 4 && miss_size[i]; i++) printf(" %zu x %zu", miss_size[i], miss_n[i]);
    printf("\n");
    if (r142) {
        /* the save's chunk and every request of the new piece size held by the region */
        bool piece_missed = false;
        for (int i = 0; i < 4; i++) piece_missed |= miss_size[i] && (miss_size[i] == piece || miss_size[i] == save_chunk);
        CHECK(refused_64k == 0 && !piece_missed, "#142: refusals with chunk %zu piece %zu: save %zu, region %zu",
              save_chunk, piece, refused_64k, (size_t)(s.refused - s0.refused));
    }
#ifndef REPLAY_ONLY
    if (!ZONES && rng_seed == SEED && !heavy && save_chunk == 65536) {
        CHECK(refused_64k > 0 && first_free > 500000, "one zone: C's refusals not reproduced (%zu refused, free %zu)", refused_64k, first_free);
    }
#endif
}

/* 2. zones: threshold, stacks in the small zone, foreign exact 0, the wipe of both zones. */
static void test_zones(void)
{
    void *a = sgtor_heap_alloc(CONFIG_SIMPLEGO_TOR_ZONE_MIN_BYTES, 0), *b = sgtor_heap_alloc(CONFIG_SIMPLEGO_TOR_ZONE_MIN_BYTES - 1, 0);
    void *st = heap_caps_malloc(36864, STACK_CAPS);
    CHECK(in_region(a) && in_region(b) && in_region(st), "blocks in the region");
    if (ZONES) {
        CHECK(in_large(a) && !in_large(b), "threshold: %d %d", in_large(a), in_large(b));
        CHECK(!in_large(st), "a stack in the small zone");
    }
    int64_t fx[4];
    CHECK(sgtor_region_foreign(fx) == 4 && fx[0] == 0 && fx[1] == 1, "foreign %lld exact %lld", (long long)fx[0], (long long)fx[1]);
    sgtor_heap_free(a); sgtor_heap_free(b); heap_caps_free(st);
    /* a small request with the small zone full goes to the large zone (counted) */
    if (ZONES) {
        int64_t z0[12], z1[12];
        sgtor_region_zones(z0, 12);
        pool_t fill = {0};
        void *p;
        int guard = 0;
        while ((p = sgtor_heap_alloc(4000, 0)) && !in_large(p) && guard++ < 4000) put(&fill, p, 4000);
        sgtor_region_zones(z1, 12);
        CHECK(p && in_large(p) && z1[9] == z0[9] + 1, "small in large: %lld -> %lld", (long long)z0[9], (long long)z1[9]);
        if (p) sgtor_heap_free(p);
        drop_all(&fill);
    }
    /* the wipe covers both zones: a block freed in each, every free byte written */
    void *x = sgtor_heap_alloc(200000, 0), *y = sgtor_heap_alloc(3000, 0);
    memset(x, 0xA5, 200000); memset(y, 0x5A, 3000);
    sgtor_heap_free(x); sgtor_heap_free(y);
    simplego_tor_region_wipe_t w;
    esp_err_t rc = simplego_tor_region_wipe(&w);
    CHECK(rc == ESP_OK && w.intact == 1 && w.not_wiped == 0, "wipe rc %d intact %d not wiped %zu", (int)rc, w.intact, w.not_wiped);
    bool clean = true;
    for (size_t i = 16; i < 200000 - 16 && clean; i++) if (((uint8_t *)x)[i] == 0xA5) clean = false;
    for (size_t i = 16; i < 3000 - 16 && clean; i++) if (((uint8_t *)y)[i] == 0x5A) clean = false;
    CHECK(clean, "a freed block's bytes left after the wipe");
    printf("  zones: wipe %zu B wiped, %zu blocks left, intact %d\n", w.wiped, w.left_blocks, w.intact);
}

/* 3. tags: the scan, a site with size and lifetime, the owner, the leftover groups. */
static void test_tags(void)
{
    /* a fake code range and a stack holding two return addresses among data */
    static uint8_t code[4096];
    sgtor_host_code_lo = (uintptr_t)code;
    sgtor_host_code_hi = (uintptr_t)code + sizeof code;
    uintptr_t fake[16] = { 7, (uintptr_t)code + 100, 0x1234, (uintptr_t)code + 100, (uintptr_t)code + 201, (uintptr_t)code + 300, 9 };
    uint32_t out[6];
    size_t k = sgtor_tag_scan_words(fake, 16, out, 6);
    CHECK(k == 2 && out[0] == (uint32_t)((uintptr_t)code + 100) && out[1] == (uint32_t)((uintptr_t)code + 300) && out[2] == 0,
          "scan: %zu %x %x (odd address skipped, repeat skipped)", k, out[0], out[1]);
    sgtor_host_stack_lo = fake;
    sgtor_host_stack_hi = fake + 16;
    sgtor_arena_begin();   /* the leftover table restarts */
    size_t sites0 = sgtor_tag_site(0, NULL, false);
    host_time_us = 1000000;
    void *big = sgtor_heap_alloc(300000, 0), *mid = sgtor_heap_alloc(70000, 0);
    void *left1 = sgtor_heap_alloc(48, 0), *left2 = sgtor_heap_alloc(56, 0), *gone = sgtor_heap_alloc(64, 0);
    int64_t o[11];
    CHECK(sgtor_tag_owner(o, 11) == 11 && o[5] == 300000 && o[6] >= 0 && o[2] >= 2, "owner size %lld site %lld live %lld",
          (long long)o[5], (long long)o[6], (long long)o[2]);
    host_time_us += 250000;
    sgtor_heap_free(mid);
    sgtor_heap_free(gone);
    size_t n = sgtor_tag_site(0, NULL, false);
    CHECK(n == sites0 + 1 || (n >= 1 && sites0 >= 1), "sites %zu (before %zu)", n, sites0);
    sgtor_tag_site_t t;
    memset(&t, 0, sizeof t);
    bool found = false;
    for (unsigned i = 0; i < n; i++) {
        sgtor_tag_site(i, &t, false);
        if (t.a[0] == (uint32_t)((uintptr_t)code + 100) && t.a[1] == (uint32_t)((uintptr_t)code + 300)) { found = true; break; }
    }
    CHECK(found && t.n == 2 && t.live == 1 && t.max_size == 300000 && t.last_life_ms == 250 && t.changed == 1,
          "site n %u live %u max %u life %u changed %u", t.n, t.live, t.max_size, t.last_life_ms, t.changed);
    sgtor_leak_group_t g[4];
    uint32_t total = 0, bytes = 0;
    size_t gk = sgtor_leak_groups(g, 4, &total, &bytes);
    CHECK(gk == 1 && total == 3 && g[0].n == 3 && g[0].min == 48 && g[0].max == 300000, "left: %zu groups, %u blocks, n %u min %u max %u",
          gk, total, g[0].n, g[0].min, g[0].max);
    sgtor_heap_free(big); sgtor_heap_free(left1); sgtor_heap_free(left2);
    gk = sgtor_leak_groups(g, 4, &total, &bytes);
    CHECK(gk == 0 && total == 0, "left after the frees: %u", total);
    sgtor_host_stack_lo = sgtor_host_stack_hi = NULL;
    printf("  tags: scan %zu addresses, site n %u live %u max %u B life %u ms, owner %lld B\n", k, t.n, t.live, t.max_size,
           t.last_life_ms, (long long)o[5]);
}

/* 4. #145 labels: per activity requests, live, refusals and their activity,
 * leftovers after a "stop" by activity, the table restarts with a start. */
static void test_labels(void)
{
#if CONFIG_SIMPLEGO_TOR_LABELS_145
    sgtor_arena_begin();
    sgtor_label_row_t r;
    CHECK(sgtor_label_row(L_SAVE, &r) == 1 && r.req == 0, "labels on, empty after a start");
    uint8_t was = sgtor_label_set(L_SAVE);
    void *a = sgtor_heap_alloc(1000, 0), *b = sgtor_heap_alloc(70000, 0);
    sgtor_label_set(L_PARSE);
    void *c = sgtor_heap_alloc(48, 0);
    void *d = sgtor_heap_realloc(c, 4000);   /* moved or grown: now the parse's 4000 B */
    sgtor_label_row(L_SAVE, &r);
    CHECK(r.req == 2 && r.live_n == 2 && r.live_b >= 71000 && r.peak_b >= 71000, "save: req %u live %u/%u", r.req, r.live_n, r.live_b);
    sgtor_label_row(L_PARSE, &r);
    CHECK(r.live_n == 1 && r.live_b >= 4000, "parse after realloc: live %u/%u", r.live_n, r.live_b);
    sgtor_label_set(L_COMPACT);
    sgtor_heap_free(b);   /* freed under another activity: counted to its maker */
    sgtor_label_row(L_SAVE, &r);
    CHECK(r.live_n == 1 && r.live_b < 2000 && r.peak_b >= 71000, "save after free: live %u/%u peak %u", r.live_n, r.live_b, r.peak_b);
    /* a refusal names the asking activity */
    sgtor_label_set(L_DECODE);
    void *e = sgtor_heap_alloc(20u * 1000u * 1000u, 0);
    CHECK(!in_region(e), "a request larger than the region is refused");
    if (e) sgtor_heap_free(e);
    uint32_t log[16], misc[3];
    size_t n = sgtor_label_refusals(log, 16, misc);
    sgtor_label_row(L_DECODE, &r);
    CHECK(n >= 1 && (log[n - 1] & 15u) == L_DECODE && (log[n - 1] >> 4) == 20u * 1000u * 1000u && r.refused == 1 &&
          r.refused_max == 20u * 1000u * 1000u, "refusal: n %zu act %u size %u", n, n ? log[n - 1] & 15u : 99, n ? log[n - 1] >> 4 : 0);
    /* "stop": a and d left: by activity */
    sgtor_label_set(was);
    sgtor_label_row(L_SAVE, &r);
    uint32_t left_save = r.live_n;
    sgtor_label_row(L_PARSE, &r);
    CHECK(left_save == 1 && r.live_n == 1, "left by activity: save %u parse %u", left_save, r.live_n);
    sgtor_arena_begin();
    sgtor_label_row(L_SAVE, &r);
    CHECK(r.live_n == 0 && r.req == 0, "a start restarts the labels");
    sgtor_heap_free(a); sgtor_heap_free(d);   /* made before this start: not followed */
    sgtor_label_refusals(log, 16, misc);
    CHECK(misc[1] == 2 && misc[0] == 0, "frees of earlier blocks %u, lost %u", misc[1], misc[0]);
    printf("  labels: save/parse/compact/decode followed, refusal by activity, leftovers by activity, restart\n");
#else
    sgtor_label_row_t r;
    CHECK(sgtor_label_row(L_SAVE, &r) == 0 && sgtor_label_set(3) == 0, "labels off: no rows");
#endif
}

int main(int argc, char **argv)
{
    if (argc > 1) rng = rng_seed = (uint32_t)strtoul(argv[1], NULL, 10);
    if (argc > 2 && strcmp(argv[2], "heavy") == 0) { heavy = true; netdir_chunks = 45; netdir_mids = 36; md_mids = 0; }
    for (int i = 3; i < argc; i++) {
        if (strncmp(argv[i], "chunk=", 6) == 0) save_chunk = (size_t)strtoul(argv[i] + 6, NULL, 10);
        else if (strncmp(argv[i], "piece=", 6) == 0) piece = (size_t)strtoul(argv[i] + 6, NULL, 10);
        else if (strcmp(argv[i], "r142") == 0) r142 = true;
        else if (strcmp(argv[i], "r145") == 0) r145 = true;
        else if (strcmp(argv[i], "gate") == 0) gate145 = true;
        else if (strcmp(argv[i], "fix") == 0) { fix145 = true; rowchunk = 30720; page145 = 0; }
        else if (strcmp(argv[i], "page=0") == 0) page145 = 0;
        else if (strcmp(argv[i], "r153") == 0) r153 = true;
        else if (strcmp(argv[i], "hold") == 0) hold153 = true;
    }
    boot();
    sgtor_arena_begin();
    printf("test_zones_141: %s\n", ZONES ? "two zones" : "one zone");
    test_zones();
    if (CONFIG_SIMPLEGO_TOR_TAGS_141) test_tags();
    test_labels();
    rng = rng_seed;
    test_replay();
    printf("test_zones_141 %s: %d failure(s)\n", ZONES ? "two zones" : "one zone", failures);
    return failures ? 1 : 0;
}
