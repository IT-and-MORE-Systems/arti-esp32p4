/**
 * test_gens_150.c - #150 host test of the generation tags (sg_tor_arena.c,
 * labels on, CONFIG_SIMPLEGO_TOR_GENS_150 on or off) on ESP-IDF 6.1.1's own
 * heap code, booted as test_region_131.c.
 *
 * On: twenty start/stop cycles; each start's blocks carry its activity and
 * its start. Every start keeps one `start` block for good (a static), leaves
 * one `circuit` block (the leak to find), and frees one block an earlier start
 * left. After each stop sgtor_label_gens() must list exactly the blocks still
 * live, by start and activity, with their bytes; the per-activity figures of
 * the start count only its own blocks (#145's meaning kept); the free of an
 * earlier start's block counts in old_free and, as in #145, unknown_free.
 * Off: no groups, and #145's per-start clearing (unknown_free for every free
 * of an earlier start's block).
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
extern void sgtor_arena_begin(void);
typedef struct { uint32_t req, kib, live_n, live_b, peak_b, at_peak_b, refused, refused_max, req_max, at_peak_n, at_peak_cls[4]; } sgtor_label_row_t;
extern uint8_t sgtor_label_set(uint8_t a);
extern int sgtor_label_row(unsigned a, sgtor_label_row_t *out);
extern size_t sgtor_label_refusals(uint32_t *out, size_t max, uint32_t misc[3]);
typedef struct { uint32_t gen, act, n, bytes; } sgtor_gen_row_t;
extern size_t sgtor_label_gens(sgtor_gen_row_t *out, size_t max, uint32_t misc[4]);

#define INTERNAL_LEN (512u * 1024u)
#define PSRAM_LEN (16u * 1024u * 1024u)
#define REGION_LEN (4u * 1024u * 1024u)
#define CYCLES 20
#define L_START 11
#define L_CIRCUIT 10
#define L_DECODE 2

static int failures;
#define CHECK(c, ...) do { if (!(c)) { failures++; printf("FAIL %s:%d: ", __FILE__, __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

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
    uint8_t *region = heap_caps_aligned_alloc(16, REGION_LEN, MALLOC_CAP_SPIRAM | MALLOC_CAP_DEFAULT);
    CHECK(region != NULL, "region block");
    CHECK(simplego_tor_set_arena(region, REGION_LEN) == ESP_OK, "set_arena");
}

static void *kept[CYCLES + 1], *leak[CYCLES + 1];
static uint32_t kept_b[CYCLES + 1], leak_b[CYCLES + 1];
static bool leak_live[CYCLES + 1];

int main(void)
{
    boot();
    printf("test_gens_150 (generation tags %s)\n", CONFIG_SIMPLEGO_TOR_GENS_150 ? "on" : "off");
    for (int c = 1; c <= CYCLES; c++) {
        sgtor_arena_begin();
        /* the start's work: most of it freed before the stop */
        sgtor_label_set(L_START);
        kept[c] = sgtor_heap_alloc(40 + (size_t)c, 0);
        kept_b[c] = (uint32_t)heap_caps_get_allocated_size(kept[c]);
        void *tmp[32];
        for (int i = 0; i < 32; i++) { sgtor_label_set(i & 1 ? L_DECODE : L_CIRCUIT); tmp[i] = sgtor_heap_alloc(16 + 8 * (size_t)i, 0); }
        sgtor_label_set(L_CIRCUIT);
        leak[c] = sgtor_heap_alloc(72, 0);
        leak_b[c] = (uint32_t)heap_caps_get_allocated_size(leak[c]);
        leak_live[c] = true;
        for (int i = 0; i < 32; i++) sgtor_heap_free(tmp[i]);
        /* an earlier start's leftover is freed during this start (c >= 3: the one of c - 2) */
        bool freed_old = c >= 3;
        if (freed_old) { sgtor_heap_free(leak[c - 2]); leak_live[c - 2] = false; }
        sgtor_label_set(0);
        /* stop: what is left */
        sgtor_label_row_t circ, st;
        sgtor_label_row(L_CIRCUIT, &circ);
        sgtor_label_row(L_START, &st);
        uint32_t lmisc[3];
        sgtor_label_refusals(NULL, 0, lmisc);
        CHECK(circ.live_n == 1 && circ.live_b == leak_b[c], "cycle %d: circuit live %u / %u B (this start's only)", c, circ.live_n, circ.live_b);
        CHECK(st.live_n == 1, "cycle %d: start live %u", c, st.live_n);
        CHECK(lmisc[1] == (freed_old ? 1u : 0u), "cycle %d: unknown_free %u", c, lmisc[1]);
        sgtor_gen_row_t g[64];
        uint32_t misc[4];
        size_t k = sgtor_label_gens(g, 64, misc);
        if (!CONFIG_SIMPLEGO_TOR_GENS_150) {
            CHECK(k == 0 && misc[0] == 0, "off: %zu groups, gen %u", k, misc[0]);
            continue;
        }
        /* expected: per earlier or this start c' <= c: start 1 block (kept[c']), circuit 1 block if live */
        uint32_t want_live = 0, got_live = 0;
        for (int cc = 1; cc <= c; cc++) {
            bool seen_s = false, seen_l = false;
            for (size_t i = 0; i < k; i++) {
                if (g[i].gen != (uint32_t)cc) continue;
                if (g[i].act == L_START) { seen_s = g[i].n == 1 && g[i].bytes == kept_b[cc]; }
                else if (g[i].act == L_CIRCUIT) { seen_l = g[i].n == 1 && g[i].bytes == leak_b[cc]; }
                else CHECK(0, "cycle %d: group gen %u act %u n %u (nothing else is live)", c, g[i].gen, g[i].act, g[i].n);
            }
            CHECK(seen_s, "cycle %d: start %d's static missing", c, cc);
            CHECK(seen_l == leak_live[cc], "cycle %d: start %d's circuit block %s", c, cc, leak_live[cc] ? "missing" : "listed after its free");
            want_live += 1 + (leak_live[cc] ? 1 : 0);
        }
        for (size_t i = 0; i < k; i++) got_live += g[i].n;
        CHECK(misc[0] == (uint32_t)c, "cycle %d: current start %u", c, misc[0]);
        CHECK(misc[1] == want_live && got_live == want_live, "cycle %d: live followed %u, listed %u, want %u", c, misc[1], got_live, want_live);
        CHECK(misc[2] == (freed_old ? 1u : 0u) && misc[3] == 0, "cycle %d: old_free %u, not listed %u", c, misc[2], misc[3]);
        if (c <= 3 || c == CYCLES)
            printf("  cycle %2d: %zu groups, live %u (statics %d, leaked circuit blocks of starts %d..%d), old_free %u\n", c, k, misc[1], c,
                   c >= 2 ? c - 1 : 1, c, misc[2]);
    }
    printf("test_gens_150 %s: %s\n", CONFIG_SIMPLEGO_TOR_GENS_150 ? "on" : "off", failures ? "FAIL" : "PASS");
    return failures ? 1 : 0;
}
