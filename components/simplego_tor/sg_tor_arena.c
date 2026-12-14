/**
 * sg_tor_arena.c - the PSRAM region a device hands to Tor (#113)
 *
 * simplego_tor_set_arena() gives Tor one contiguous PSRAM region, reserved by
 * the device at boot before its heap fragments. A separate heap (ESP-IDF
 * multi_heap, TLSF) is laid over it. The archive's global allocator sends every
 * request of at least CONFIG_SIMPLEGO_TOR_ARENA_THRESHOLD_KB here and never to
 * the normal heap; a request that does not fit is refused (the start ends with
 * BLOCKED, reason MEMORY). A block made here stays here when it is resized.
 *
 * Lifetime: the heap is laid out again over the whole region at every start
 * (sgtor_arena_begin, called by the archive), so each start finds it empty.
 * Between a stop and the next start nothing of Tor points into it and nothing
 * here reads it: the device may zero it. Without simplego_tor_set_arena()
 * nothing of this is used (the archive behaves as 0.112.0).
 *
 * Copyright (C) 2026 Sascha Dämgen, IT & MORE Systems
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "sdkconfig.h"
#include "esp_err.h"
#include "esp_memory_utils.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "multi_heap.h"
#include "simplego_tor_start.h"

#ifndef CONFIG_SIMPLEGO_TOR_ARENA_THRESHOLD_KB
#define CONFIG_SIMPLEGO_TOR_ARENA_THRESHOLD_KB 1024
#endif
/* The region must hold at least one block of the threshold and the heap's own
 * bookkeeping. */
#define ARENA_FLOOR ((size_t)CONFIG_SIMPLEGO_TOR_ARENA_THRESHOLD_KB * 1024u + 64u * 1024u)
/* The most recent blocks made in the region, for the lab's rows (no addresses).
 * The desk app's lab code mirrors this layout (sgtor_arena_history). */
#define HIST 32
typedef struct {
    uint32_t size;        /* requested bytes (after the last resize) */
    uint32_t used_after;  /* region bytes in use right after it was made */
    uint32_t made_ms;     /* ms since boot */
    uint32_t freed_ms;    /* 0 while it lives */
    uint8_t step;         /* the session step (archive) */
    char task[16];        /* the FreeRTOS task that asked */
} sgtor_arena_block_t;

static struct {
    uint8_t *base;
    size_t len;
    multi_heap_handle_t heap;
    SemaphoreHandle_t mx;
    StaticSemaphore_t mx_buf;
    bool begun;            /* a start has begun since the region was set */
    bool open;             /* the heap is laid out (between begin and the next begin) */
    size_t used, peak, blocks, refused, biggest, largest_empty;
    size_t refused_size;
    uint32_t starts, not_empty_at_begin;
    sgtor_arena_block_t hist[HIST];
    void *hist_ptr[HIST];
    unsigned hist_next;
} A;

static inline void lock(void) { xSemaphoreTake(A.mx, portMAX_DELAY); }
static inline void unlock(void) { xSemaphoreGive(A.mx); }

static size_t largest_now(void)
{
    multi_heap_info_t info;
    multi_heap_get_info(A.heap, &info);
    return info.largest_free_block;
}

/* Lay the heap over the whole region (no block lives in it). */
static bool lay_out(void)
{
    A.heap = multi_heap_register(A.base, A.len);
    if (!A.heap) return false;
    A.open = true;
    A.largest_empty = largest_now();
    return true;
}

esp_err_t simplego_tor_set_arena(void *base, size_t len)
{
    if (A.base) return ESP_ERR_INVALID_STATE;            /* once per boot */
    if (A.begun) return ESP_ERR_INVALID_STATE;
    if (!base || ((uintptr_t)base & 15u) != 0) return ESP_ERR_INVALID_ARG;
    if (len < ARENA_FLOOR) return ESP_ERR_INVALID_SIZE;
    if (!esp_ptr_external_ram(base) || !esp_ptr_external_ram((uint8_t *)base + len - 1)) return ESP_ERR_INVALID_ARG;
    A.mx = xSemaphoreCreateMutexStatic(&A.mx_buf);
    A.base = base;
    A.len = len;
    if (!lay_out()) {
        A.base = NULL;
        A.len = 0;
        return ESP_FAIL;
    }
    return ESP_OK;
}

esp_err_t simplego_tor_arena_stats(simplego_tor_arena_stats_t *out)
{
    if (!out) return ESP_ERR_INVALID_ARG;
    memset(out, 0, sizeof *out);
    if (!A.base) return ESP_ERR_INVALID_STATE;
    lock();
    out->len = A.len;
    out->used = A.used;
    out->peak = A.peak;
    out->blocks = A.blocks;
    out->refused = A.refused;
    out->refused_size = A.refused_size;
    out->biggest = A.biggest;
    /* With no block in it the region may have been zeroed by the device: its
     * heap is not read then (laid out again at the next start). */
    out->largest_free = A.blocks == 0 ? A.largest_empty : largest_now();
    unlock();
    return ESP_OK;
}

/* ---- the archive's side (not in a public header) ------------------------- */

/* The threshold in bytes, 0 if no region was set. */
size_t sgtor_arena_threshold(void) { return A.base ? (size_t)CONFIG_SIMPLEGO_TOR_ARENA_THRESHOLD_KB * 1024u : 0; }

/* The region's bounds (0, 0 if none). */
void sgtor_arena_bounds(uintptr_t *lo, uintptr_t *hi)
{
    *lo = (uintptr_t)A.base;
    *hi = (uintptr_t)A.base + A.len;
}

/* A start begins: the heap is laid out again over the whole region if no block
 * lives in it (else one did survive a stop: counted, and the heap is kept). */
void sgtor_arena_begin(void)
{
    if (!A.base) { A.begun = true; return; }
    lock();
    A.begun = true;
    A.starts++;
    if (A.blocks == 0) {
        (void)lay_out();
        A.peak = 0;
    } else {
        A.not_empty_at_begin++;
    }
    unlock();
}

static void hist_add(void *p, size_t bytes, uint8_t step)
{
    unsigned i = A.hist_next++ % HIST;
    sgtor_arena_block_t *h = &A.hist[i];
    memset(h, 0, sizeof *h);
    h->size = bytes;
    h->step = step;
    h->made_ms = (uint32_t)(esp_timer_get_time() / 1000);
    const char *name = pcTaskGetName(NULL);
    if (name) strlcpy(h->task, name, sizeof h->task);
    h->used_after = A.used;
    A.hist_ptr[i] = p;
}
static void hist_free(void *p)
{
    for (unsigned i = 0; i < HIST; i++) {
        if (A.hist_ptr[i] == p) {
            A.hist[i].freed_ms = (uint32_t)(esp_timer_get_time() / 1000);
            A.hist_ptr[i] = NULL;
        }
    }
}
static void refuse(size_t bytes)
{
    A.refused++;
    A.refused_size = bytes;
}
static void count_in(void *p)
{
    A.used += multi_heap_get_allocated_size(A.heap, p);
    A.blocks++;
    if (A.used > A.peak) A.peak = A.used;
}

void *sgtor_arena_alloc(size_t bytes, size_t align, uint8_t step)
{
    if (!A.base) return NULL;
    lock();
    if (bytes > A.biggest) A.biggest = bytes;
    void *p = A.open ? multi_heap_aligned_alloc(A.heap, bytes, align < 4 ? 4 : align) : NULL;
    if (p) { count_in(p); hist_add(p, bytes, step); }
    else refuse(bytes);
    unlock();
    return p;
}

void sgtor_arena_free(void *p)
{
    if (!p) return;
    lock();
    size_t n = multi_heap_get_allocated_size(A.heap, p);
    A.used -= n < A.used ? n : A.used;
    if (A.blocks) A.blocks--;
    hist_free(p);
    multi_heap_free(A.heap, p);
    unlock();
}

/* Resize a block of the region inside the region (a shrink stays in place);
 * null keeps the old block. Natural alignment (4) only: the archive moves
 * other blocks itself. */
void *sgtor_arena_realloc(void *p, size_t bytes, uint8_t step)
{
    lock();
    if (bytes > A.biggest) A.biggest = bytes;
    size_t before = multi_heap_get_allocated_size(A.heap, p);
    void *q = multi_heap_realloc(A.heap, p, bytes);
    if (q) {
        A.used -= before < A.used ? before : A.used;
        A.used += multi_heap_get_allocated_size(A.heap, q);
        if (A.used > A.peak) A.peak = A.used;
        if (q != p) { hist_free(p); hist_add(q, bytes, step); }
        else {
            for (unsigned i = 0; i < HIST; i++) if (A.hist_ptr[i] == p) A.hist[i].size = bytes;
        }
    } else {
        refuse(bytes);
    }
    unlock();
    return q;
}

/* The largest free block of the region now (0 if none). */
size_t sgtor_arena_largest_free(void)
{
    if (!A.base) return 0;
    lock();
    size_t l = A.blocks == 0 ? A.largest_empty : largest_now();
    unlock();
    return l;
}

/* Lab rows: the most recent region blocks (no addresses), and the counts of
 * starts and of starts that found a block left in the region. */
unsigned sgtor_arena_history(sgtor_arena_block_t *out, unsigned max, uint32_t *starts, uint32_t *not_empty)
{
    if (!A.base) return 0;
    lock();
    unsigned n = 0, total = A.hist_next < HIST ? A.hist_next : HIST;
    for (unsigned k = 0; k < total && n < max; k++) {
        unsigned i = (A.hist_next - total + k) % HIST;
        out[n++] = A.hist[i];
    }
    if (starts) *starts = A.starts;
    if (not_empty) *not_empty = A.not_empty_at_begin;
    unlock();
    return n;
}
