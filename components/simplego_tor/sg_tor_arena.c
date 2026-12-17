/**
 * sg_tor_arena.c - the one PSRAM region all of Tor lives in (#130)
 *
 * simplego_tor_set_arena() gives Tor one contiguous PSRAM region, reserved by
 * the device at boot. Since #130 the region is Tor's whole memory: it is
 * registered as an ESP-IDF heap of its own (heap_caps_add_region_with_caps,
 * a TLSF heap with its own lock) whose capabilities carry a bit no other code
 * of the device asks for (MALLOC_CAP_PID7, "PIDs are not currently used").
 #131: the region carries that bit and nothing else (caps {PID7, 0, 0}). ESP-IDF
 * serves a request from a heap only if the heap has at least one of the
 * request's bits at a priority and all of them over its priorities
 * (heap_caps_base.c, heap_caps_malloc_base), so a request without PID7 (plain
 * SPIRAM, 8BIT, 32BIT, DEFAULT, ...) can never land in the region, however
 * full the device's heaps are. Every allocation of Tor asks for that bit, so it
 * is served from the region only:
 *   - the Rust heap of every size (the archive's global allocator:
 *     lab_alloc, lab_realloc, sgtor_heap_free),
 *   - Tor's C heap (zstd, SQLite, ring: tor_c_malloc and friends),
 *   - the stacks of Tor's threads (esp_pthread stack_alloc_caps,
 *     sg_tor_threads.c), freed by FreeRTOS into the region when a thread ends.
 *     esp_pthread and FreeRTOS insist on 8BIT and SPIRAM in a stack's caps
 *     (pthread.c esp_pthread_set_cfg, freertos_tasks_c_additions.h
 *     prvTaskCreateDynamicPinnedToCoreWithCaps), so Tor's threads ask for
 *     PID7 | SPIRAM | 8BIT (SGTOR_CAPS_STACK) and the component links with
 *     --wrap=heap_caps_malloc: __wrap_heap_caps_malloc below turns exactly
 *     that request into PID7 alone; every other request passes unchanged.
 * ESP-IDF registers the
 * region in front of the device's PSRAM heap, so heap_caps_free() and
 * heap_caps_realloc() find it by address.
 *
 * Fragmentation: TLSF (good fit, immediate coalescing). The large texts of
 * the directory no longer live in memory (streamed through the card since
 * #120 to #125); a request of 1 MiB or more is tried only if the region's
 * largest free block holds it (the archive asks fallibly: a refusal is an
 * error, the start ends with BLOCKED, reason MEMORY). A reserve at the end of
 * the region (SGTOR_REGION_RESERVE) is never planned for: when the free part
 * of the region falls below it, the start stops (BLOCKED, reason MEMORY)
 * while the small requests still in flight are served from the reserve.
 * Only if even that is gone is a small request (< SGTOR_ESCAPE_MAX) served
 * from the device's PSRAM heap instead of aborting: counted ("escaped"),
 * expected 0, and the start stops. A large request is never served outside.
 *
 * Lifetime: the region is registered once per boot and stays Tor's until the
 * device restarts. A stop frees Tor's blocks back into it (what Tor keeps for
 * the boot, its statics, stays; simplego_tor_region_stats tells how much).
 * A start, a stop, a cancel and the next start in the same boot use the same
 * heap; nothing is laid out again.
 *
 * Without simplego_tor_set_arena() Tor allocates from the device's PSRAM heap
 * as before (0.112.0).
 *
 * Copyright (C) 2026 Sascha Dämgen, IT & MORE Systems
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include "sdkconfig.h"
#include "esp_attr.h"
#include "esp_err.h"
#include "esp_heap_caps.h"
#include "esp_heap_caps_init.h"
#include "esp_memory_utils.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "simplego_tor_start.h"

/* Tor's private capability: only Tor's requests carry it. */
#define SGTOR_CAP_OWN MALLOC_CAP_PID7
/* What Tor's heap asks for with a region: its bit alone (#131). */
#define SGTOR_CAPS_REGION SGTOR_CAP_OWN
/* What Tor's thread stacks ask for with a region: esp_pthread and FreeRTOS
 * require 8BIT and SPIRAM (or INTERNAL) in a stack's caps; the wrap below
 * serves exactly this request from the region (PID7 alone). */
#define SGTOR_CAPS_STACK (SGTOR_CAP_OWN | MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
/* Without a region, and for an escape: the device's PSRAM heap. */
#define SGTOR_CAPS_PSRAM (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)
/* The region's capabilities by priority (#131): Tor's bit and nothing else.
 * No request without PID7 matches it at any priority (#130 had
 * SPIRAM | 8BIT | 32BIT at the last priority: a plain PSRAM request fell into
 * the region when the device's PSRAM heap was full). */
static const uint32_t s_region_caps[3] = { SGTOR_CAP_OWN, 0, 0 };

/* Every heap_caps_malloc() of the image passes here (-Wl,--wrap, CMakeLists).
 * Only Tor's stack request (SGTOR_CAPS_STACK, made by FreeRTOS for a thread
 * esp_pthread creates with Tor's configuration) is changed: it is served from
 * the region (PID7 alone). Every other request goes to ESP-IDF unchanged. In
 * IRAM, as heap_caps_malloc. */
void *__real_heap_caps_malloc(size_t size, uint32_t caps);
void *__wrap_heap_caps_malloc(size_t size, uint32_t caps);
IRAM_ATTR void *__wrap_heap_caps_malloc(size_t size, uint32_t caps)
{
    if (__builtin_expect(caps == SGTOR_CAPS_STACK, 0)) caps = SGTOR_CAP_OWN;
    return __real_heap_caps_malloc(size, caps);
}

/* The smallest region accepted (a start needs more: SIMPLEGO_TOR_ARENA_MIN_BYTES). */
#define SGTOR_REGION_FLOOR ((size_t)2u * 1024u * 1024u)
/* Free bytes below which the start stops (BLOCKED, reason MEMORY). */
#define SGTOR_REGION_RESERVE ((size_t)256u * 1024u)
#define SGTOR_REGION_REARM ((size_t)128u * 1024u)
/* Requests below this size are never refused (a refusal would abort Rust:
 * the archive asks fallibly only from 1 MiB on, alloc::CONTIG): served from
 * the reserve, or, past it, from the device's PSRAM heap. */
#define SGTOR_ESCAPE_MAX ((size_t)1024u * 1024u)
/* Escaped blocks followed one by one (more are counted, not followed). */
#define SGTOR_ESCAPE_SLOTS 64
/* Names of Tor's threads (sgtor_thread_next), for the stack rows. */
#define SGTOR_THREAD_NAMES 16

static struct {
    uintptr_t lo, hi;          /* the region, [lo, hi) */
    size_t len;
    atomic_bool on;            /* registered as a heap */
    atomic_bool begun;         /* a start has begun (the region can no longer be set) */
    atomic_size_t peak;        /* most in use at once since the current start */
    atomic_size_t peak_boot;   /* since the region was set (ESP-IDF sets a late heap's minimum free to 0) */
    atomic_size_t refused, refused_size, biggest;
    atomic_size_t low;         /* times the free part fell below the reserve */
    atomic_bool below;         /* below the reserve now (re-armed above reserve + REARM) */
    atomic_size_t escaped, escaped_bytes, escaped_live, escaped_live_peak, escaped_lost;
    atomic_size_t starts, not_empty_at_start, used_at_start;
    atomic_size_t wipes;       /* simplego_tor_region_wipe calls that wiped (#131) */
    atomic_size_t tor_bytes;   /* Tor's blocks in the region made here (heap block sizes; stacks not) */
    atomic_uintptr_t esc_ptr[SGTOR_ESCAPE_SLOTS];
    atomic_size_t esc_size[SGTOR_ESCAPE_SLOTS];
    const char *names[SGTOR_THREAD_NAMES];
    atomic_uint n_names;
} R;

static inline bool in_region(const void *p)
{
    uintptr_t a = (uintptr_t)p;
    return a >= R.lo && a < R.hi;
}

esp_err_t simplego_tor_set_arena(void *base, size_t len)
{
    if (atomic_load(&R.on) || atomic_load(&R.begun)) return ESP_ERR_INVALID_STATE;   /* once per boot, before a start */
    if (!base || ((uintptr_t)base & 15u) != 0) return ESP_ERR_INVALID_ARG;
    len &= ~(size_t)15u;
    if (len < SGTOR_REGION_FLOOR) return ESP_ERR_INVALID_SIZE;
    if (!esp_ptr_external_ram(base) || !esp_ptr_external_ram((uint8_t *)base + len - 1)) return ESP_ERR_INVALID_ARG;
    intptr_t start = (intptr_t)base, end = start + (intptr_t)len;
    esp_err_t rc = heap_caps_add_region_with_caps(s_region_caps, start, end);
    if (rc != ESP_OK) return rc == ESP_ERR_INVALID_SIZE ? ESP_ERR_INVALID_SIZE : ESP_FAIL;
    R.lo = (uintptr_t)start;
    R.hi = (uintptr_t)end;
    R.len = len;
    atomic_store(&R.on, true);
    return ESP_OK;
}

/* ---- the figures ---------------------------------------------------------- */

static size_t free_now(void) { return heap_caps_get_free_size(SGTOR_CAP_OWN); }
static size_t used_now(void) { size_t f = free_now(); return R.len > f ? R.len - f : 0; }

static void atomic_max(atomic_size_t *a, size_t v)
{
    size_t p = atomic_load_explicit(a, memory_order_relaxed);
    while (v > p && !atomic_compare_exchange_weak_explicit(a, &p, v, memory_order_relaxed, memory_order_relaxed)) {}
}

/* After a block was made in the region: the peak, and the reserve. */
static void after_region_alloc(void)
{
    size_t f = free_now();
    atomic_max(&R.peak, R.len > f ? R.len - f : 0);
    atomic_max(&R.peak_boot, R.len > f ? R.len - f : 0);
    if (f < SGTOR_REGION_RESERVE) {
        if (!atomic_exchange(&R.below, true)) atomic_fetch_add(&R.low, 1);
    } else if (f >= SGTOR_REGION_RESERVE + SGTOR_REGION_REARM) {
        atomic_store_explicit(&R.below, false, memory_order_relaxed);
    }
}

static void refuse(size_t bytes)
{
    atomic_fetch_add(&R.refused, 1);
    atomic_store(&R.refused_size, bytes);
}

static void escape_add(void *p)
{
    size_t sz = heap_caps_get_allocated_size(p);
    atomic_fetch_add(&R.escaped, 1);
    atomic_fetch_add(&R.escaped_bytes, sz);
    size_t live = atomic_fetch_add(&R.escaped_live, sz) + sz;
    atomic_max(&R.escaped_live_peak, live);
    for (int i = 0; i < SGTOR_ESCAPE_SLOTS; i++) {
        uintptr_t z = 0;
        if (atomic_compare_exchange_strong(&R.esc_ptr[i], &z, (uintptr_t)p)) {
            atomic_store(&R.esc_size[i], sz);
            return;
        }
    }
    atomic_fetch_add(&R.escaped_lost, 1);
}

/* An escaped block is freed (or moved): it is no longer live outside. */
static void escape_gone(const void *p)
{
    if (atomic_load_explicit(&R.escaped_live, memory_order_relaxed) == 0) return;
    for (int i = 0; i < SGTOR_ESCAPE_SLOTS; i++) {
        uintptr_t want = (uintptr_t)p;
        if (atomic_load_explicit(&R.esc_ptr[i], memory_order_relaxed) == want &&
            atomic_compare_exchange_strong(&R.esc_ptr[i], &want, 0)) {
            atomic_fetch_sub(&R.escaped_live, atomic_exchange(&R.esc_size[i], 0));
            return;
        }
    }
}

/* ---- the archive's side (not in a public header) ------------------------- */

/* The capabilities Tor's thread stacks are allocated with (sg_tor_threads.c). */
uint32_t sgtor_heap_caps(void) { return atomic_load(&R.on) ? SGTOR_CAPS_STACK : SGTOR_CAPS_PSRAM; }

/* 1 if Tor lives in the region. */
int sgtor_region_on(void) { return atomic_load(&R.on) ? 1 : 0; }

/* Every allocation of Tor (Rust and C). Alignment 0: the heap's own. */
void *sgtor_heap_alloc(size_t bytes, size_t align)
{
    if (!atomic_load(&R.on)) {
        return align ? heap_caps_aligned_alloc(align, bytes, SGTOR_CAPS_PSRAM) : heap_caps_malloc(bytes, SGTOR_CAPS_PSRAM);
    }
    atomic_max(&R.biggest, bytes);
    void *p = align ? heap_caps_aligned_alloc(align, bytes, SGTOR_CAPS_REGION) : heap_caps_malloc(bytes, SGTOR_CAPS_REGION);
    if (p) {
        atomic_fetch_add(&R.tor_bytes, heap_caps_get_allocated_size(p));
        after_region_alloc();
        return p;
    }
    refuse(bytes);
    if (bytes >= SGTOR_ESCAPE_MAX) return NULL;
    /* The reserve is gone too: never an abort. Outside, counted; the start stops. */
    if (!atomic_exchange(&R.below, true)) atomic_fetch_add(&R.low, 1);
    p = align ? heap_caps_aligned_alloc(align, bytes, SGTOR_CAPS_PSRAM) : heap_caps_malloc(bytes, SGTOR_CAPS_PSRAM);
    if (p) escape_add(p);
    return p;
}

void sgtor_heap_free(void *p)
{
    if (!p) return;
    if (in_region(p)) {
        atomic_fetch_sub(&R.tor_bytes, heap_caps_get_allocated_size(p));
    } else if (atomic_load(&R.on)) {
        /* #131: an escaped block (outside the region, in the device's heap)
         * is zeroed before it goes back: simplego_tor_region_wipe() cannot
         * reach it there. */
        escape_gone(p);
        memset(p, 0, heap_caps_get_allocated_size(p));
    }
    heap_caps_free(p);
}

/* The heap's own realloc (in place when it can be; null keeps the old block).
 * A block outside the region (an escape, or made before the region was set)
 * moves into it when it is resized. */
void *sgtor_heap_realloc(void *p, size_t bytes)
{
    if (!atomic_load(&R.on)) return heap_caps_realloc(p, bytes, SGTOR_CAPS_PSRAM);
    if (bytes == 0) { sgtor_heap_free(p); return NULL; }
    atomic_max(&R.biggest, bytes);
    bool outside = p && !in_region(p);
    size_t before = p && !outside ? heap_caps_get_allocated_size(p) : 0;
    void *q;
    if (outside) {
        /* #131: moved into the region by hand, so that the old block is
         * zeroed before it goes back to the device's heap. */
        q = heap_caps_malloc(bytes, SGTOR_CAPS_REGION);
        if (q) {
            size_t old = heap_caps_get_allocated_size(p);
            memcpy(q, p, old < bytes ? old : bytes);
            sgtor_heap_free(p);
        }
    } else {
        q = heap_caps_realloc(p, bytes, SGTOR_CAPS_REGION);
    }
    if (q) {
        atomic_fetch_add(&R.tor_bytes, heap_caps_get_allocated_size(q));
        atomic_fetch_sub(&R.tor_bytes, before);
        after_region_alloc();
        return q;
    }
    refuse(bytes);
    if (bytes >= SGTOR_ESCAPE_MAX) return NULL;
    if (!atomic_exchange(&R.below, true)) atomic_fetch_add(&R.low, 1);
    q = heap_caps_aligned_alloc(4, bytes, SGTOR_CAPS_PSRAM);
    if (!q) return NULL;
    if (p) {
        size_t old = heap_caps_get_allocated_size(p);
        memcpy(q, p, old < bytes ? old : bytes);
        sgtor_heap_free(p);   /* zeroed if outside the region (#131) */
    }
    escape_add(q);
    return q;
}

/* The largest block a request may get now. */
size_t sgtor_heap_largest_free(void)
{
    return heap_caps_get_largest_free_block(atomic_load(&R.on) ? SGTOR_CAP_OWN : SGTOR_CAPS_PSRAM);
}

/* Heap info of the heap Tor allocates from (resource rows, the save's gate). */
void sgtor_heap_info(multi_heap_info_t *out)
{
    heap_caps_get_info(out, atomic_load(&R.on) ? SGTOR_CAP_OWN : SGTOR_CAPS_PSRAM);
}

/* Events that stop a start (BLOCKED, reason MEMORY): the free part fell below
 * the reserve, a request was refused, a block escaped. Since boot. */
size_t sgtor_region_short(void)
{
    return atomic_load(&R.low) + atomic_load(&R.refused) + atomic_load(&R.escaped);
}

/* Names of Tor's threads (sgtor_thread_next), for the stack rows. */
void sgtor_region_thread_name(const char *name)
{
    if (!name) return;
    unsigned n = atomic_load(&R.n_names);
    for (unsigned i = 0; i < n && i < SGTOR_THREAD_NAMES; i++) if (R.names[i] == name || strcmp(R.names[i], name) == 0) return;
    n = atomic_fetch_add(&R.n_names, 1);
    if (n < SGTOR_THREAD_NAMES) R.names[n] = name;
}

static bool tor_thread(const char *task)
{
    unsigned n = atomic_load(&R.n_names);
    for (unsigned i = 0; i < n && i < SGTOR_THREAD_NAMES; i++) {
        if (R.names[i] && strncmp(R.names[i], task, configMAX_TASK_NAME_LEN - 1) == 0) return true;
    }
    return false;
}

/* Stacks: [threads of Tor with the stack in the region, their stack bytes,
 * threads of Tor with the stack outside it, their stack bytes (heap blocks
 * only), every other task's stack found in the region (expected 0)]; -1
 * each without FreeRTOS trace facility. */
void sgtor_region_stacks(int64_t out[5])
{
    for (int i = 0; i < 5; i++) out[i] = -1;
#if CONFIG_FREERTOS_USE_TRACE_FACILITY
    static TaskStatus_t tasks[64];
    UBaseType_t n = uxTaskGetSystemState(tasks, 64, NULL);
    for (int i = 0; i < 5; i++) out[i] = 0;
    for (UBaseType_t i = 0; i < n; i++) {
        uint8_t *stack = (uint8_t *)xTaskGetStackStart(tasks[i].xHandle);
        bool mine = tor_thread(tasks[i].pcTaskName);
        size_t sz = stack && esp_ptr_external_ram(stack) ? heap_caps_get_allocated_size(stack) : 0;
        if (stack && in_region(stack)) {
            if (mine) { out[0]++; out[1] += (int64_t)sz; } else { out[4]++; }
        } else if (mine) {
            out[2]++; out[3] += (int64_t)sz;
        }
    }
#endif
}

esp_err_t simplego_tor_region_stats(simplego_tor_region_stats_t *out)
{
    if (!out) return ESP_ERR_INVALID_ARG;
    memset(out, 0, sizeof *out);
    if (!atomic_load(&R.on)) return ESP_ERR_INVALID_STATE;
    multi_heap_info_t i;
    heap_caps_get_info(&i, SGTOR_CAP_OWN);
    out->len = R.len;
    out->used = R.len > i.total_free_bytes ? R.len - i.total_free_bytes : 0;
    out->peak = atomic_load(&R.peak);
    if (out->used > out->peak) out->peak = out->used;
    out->peak_since_boot = atomic_load(&R.peak_boot);
    if (out->used > out->peak_since_boot) out->peak_since_boot = out->used;
    out->largest_free = i.largest_free_block;
    out->blocks = i.allocated_blocks;
    out->free_blocks = i.free_blocks;
    out->refused = atomic_load(&R.refused);
    out->refused_size = atomic_load(&R.refused_size);
    out->biggest = atomic_load(&R.biggest);
    out->below_reserve = atomic_load(&R.low);
    out->reserve = SGTOR_REGION_RESERVE;
    out->escaped = atomic_load(&R.escaped);
    out->escaped_bytes = atomic_load(&R.escaped_bytes);
    out->escaped_live = atomic_load(&R.escaped_live);
    out->starts = atomic_load(&R.starts);
    out->used_at_start = atomic_load(&R.used_at_start);
    out->tor_block_bytes = atomic_load(&R.tor_bytes);
    out->all_block_bytes = i.total_allocated_bytes;
    return ESP_OK;
}

/* Rows (archive side): [len, used, peak (start), peak (boot), largest free,
 * blocks, free blocks, refused, last refused size, biggest request, times
 * below the reserve, escaped, escaped bytes, escaped live, escaped live peak,
 * escaped not followed, starts, used at the last start, Tor's block bytes in
 * the region (its Rust and C heap, heap block sizes), all block bytes in the
 * region]. All block bytes minus Tor's block bytes minus Tor's stack bytes
 * (sgtor_region_stacks) is what of the region is not Tor's (expected 0). */
size_t sgtor_region_row(int64_t *out, size_t n)
{
    simplego_tor_region_stats_t s;
    if (n < 20 || simplego_tor_region_stats(&s) != ESP_OK) return 0;
    multi_heap_info_t i;
    heap_caps_get_info(&i, SGTOR_CAP_OWN);
    int64_t v[20] = {
        (int64_t)s.len, (int64_t)s.used, (int64_t)s.peak, (int64_t)s.peak_since_boot, (int64_t)s.largest_free,
        (int64_t)s.blocks, (int64_t)s.free_blocks, (int64_t)s.refused, (int64_t)s.refused_size, (int64_t)s.biggest,
        (int64_t)s.below_reserve, (int64_t)s.escaped, (int64_t)s.escaped_bytes, (int64_t)s.escaped_live,
        (int64_t)atomic_load(&R.escaped_live_peak), (int64_t)atomic_load(&R.escaped_lost), (int64_t)s.starts,
        (int64_t)s.used_at_start, (int64_t)atomic_load(&R.tor_bytes), (int64_t)i.total_allocated_bytes,
    };
    memcpy(out, v, sizeof v);
    return 20;
}

/* ---- #131: the secure wipe and the region's overhead -------------------- */

/* The heap is ESP-IDF's TLSF (tlsf_block_functions.h, block_header_t). The
 * walker (heap_caps_walk -> multi_heap_walk -> tlsf_walk_pool, under the heap's
 * lock) gives each block's payload pointer and size. A free block's payload
 * [ptr, ptr + size) holds the heap's own words at both ends: the free list's
 * next_free and prev_free at the start, and the next block's prev_phys_block
 * at the end (block_next: the next header starts at ptr + size -
 * block_header_overhead). Everything between is free data: the wipe writes it. */
#define SGTOR_FREE_HEAD (2u * sizeof(void *))
#define SGTOR_FREE_TAIL (sizeof(void *))
/* ESP-IDF's comprehensive poisoning keeps free bytes at 0xFE and checks them
 * when it hands a block out: then the wipe writes that pattern (no data). */
#if CONFIG_HEAP_POISONING_COMPREHENSIVE
#define SGTOR_WIPE_BYTE 0xFE
#else
#define SGTOR_WIPE_BYTE 0x00
#endif

typedef struct {
    bool wipe;                /* write the free bytes (else count only) */
    uintptr_t lo, hi;
    size_t blocks, used_blocks, used_bytes, free_blocks, free_bytes;
    size_t wiped, meta_free, left_nonzero, largest_free;
} sgtor_walk_t;

static bool region_walker(walker_heap_into_t heap, walker_block_info_t b, void *user)
{
    sgtor_walk_t *w = user;
    if ((uintptr_t)heap.start < w->lo || (uintptr_t)heap.start >= w->hi) return true;   /* another heap */
    w->blocks++;
    if (b.used) {
        w->used_blocks++;
        w->used_bytes += b.size;
        return true;
    }
    w->free_blocks++;
    w->free_bytes += b.size;
    if (b.size > w->largest_free) w->largest_free = b.size;
    if (b.size <= SGTOR_FREE_HEAD + SGTOR_FREE_TAIL) { w->meta_free += b.size; return true; }
    uint8_t *d = (uint8_t *)b.ptr + SGTOR_FREE_HEAD;
    size_t n = b.size - SGTOR_FREE_HEAD - SGTOR_FREE_TAIL;
    w->meta_free += SGTOR_FREE_HEAD + SGTOR_FREE_TAIL;
    if (w->wipe) {
        memset(d, SGTOR_WIPE_BYTE, n);
        w->wiped += n;
    } else {
        for (size_t k = 0; k < n; k++) if (d[k] != SGTOR_WIPE_BYTE) { w->left_nonzero += n - k; break; }
    }
    return true;
}

static void region_walk(sgtor_walk_t *w)
{
    w->lo = R.lo;
    w->hi = R.hi;
    heap_caps_walk(SGTOR_CAP_OWN, region_walker, w);
}

/* Tor's threads that still exist (running, or ended and waiting for the idle
 * task to free their stack); -1 without FreeRTOS trace facility. */
static int tor_threads_alive(void)
{
#if CONFIG_FREERTOS_USE_TRACE_FACILITY
    static TaskStatus_t tasks[64];
    UBaseType_t n = uxTaskGetSystemState(tasks, 64, NULL);
    int alive = 0;
    for (UBaseType_t i = 0; i < n; i++) {
        if (tor_thread(tasks[i].pcTaskName)) alive++;
        else if (in_region(xTaskGetStackStart(tasks[i].xHandle))) alive++;   /* a stack in the region: Tor's */
    }
    return alive;
#else
    return -1;
#endif
}

esp_err_t simplego_tor_region_wipe(simplego_tor_region_wipe_t *out)
{
    if (!out) return ESP_ERR_INVALID_ARG;
    memset(out, 0, sizeof *out);
    if (!atomic_load(&R.on)) return ESP_ERR_INVALID_STATE;
    int alive = tor_threads_alive();
    out->threads_alive = alive < 0 ? 0 : (size_t)alive;
    if (alive > 0) return ESP_ERR_INVALID_STATE;   /* Tor's stop has not returned yet: nothing wiped */
    sgtor_walk_t w = { .wipe = true };
    region_walk(&w);
    sgtor_walk_t c = { .wipe = false };
    region_walk(&c);   /* the check: every free data byte is now the wipe byte */
    out->len = R.len;
    out->wiped = w.wiped;
    out->metadata_free = w.meta_free;
    out->free_blocks = w.free_blocks;
    out->left_blocks = w.used_blocks;
    out->left_bytes = w.used_bytes;
    out->not_wiped = c.left_nonzero;
    out->escaped_live = atomic_load(&R.escaped_live);
    out->intact = heap_caps_check_integrity(SGTOR_CAP_OWN, false) ? 1 : 0;
    atomic_fetch_add(&R.wipes, 1);
    return out->intact && out->not_wiped == 0 ? ESP_OK : ESP_FAIL;
}

/* Rows (archive side, #131): the region's overhead next to Tor's bytes:
 * [len, heap control and block headers (len - used blocks - free blocks),
 *  used block bytes, Tor's heap block bytes, free bytes, largest free block,
 *  free blocks, fragmentation in per mille (1000 - 1000 * largest / free),
 *  used blocks, wipes since boot]. */
size_t sgtor_region_overhead(int64_t *out, size_t n)
{
    if (n < 10 || !atomic_load(&R.on)) return 0;
    sgtor_walk_t w = { .wipe = false };
    region_walk(&w);
    size_t blocks_total = w.used_bytes + w.free_bytes;
    int64_t v[10] = {
        (int64_t)R.len, (int64_t)(R.len > blocks_total ? R.len - blocks_total : 0), (int64_t)w.used_bytes,
        (int64_t)atomic_load(&R.tor_bytes), (int64_t)w.free_bytes, (int64_t)w.largest_free, (int64_t)w.free_blocks,
        w.free_bytes ? (int64_t)(1000 - (uint64_t)w.largest_free * 1000u / w.free_bytes) : 0,
        (int64_t)w.used_blocks, (int64_t)atomic_load(&R.wipes),
    };
    memcpy(out, v, sizeof v);
    return 10;
}

/* The blocks still allocated in the region (#131): their heap block sizes,
 * at most `max`, in address order; returns how many there are in all. After a
 * stop these are Tor's boot-time statics (sizes only, no contents, no
 * addresses). */
typedef struct { uint32_t *out; size_t max, n; uintptr_t lo, hi; } sgtor_left_t;
static bool left_walker(walker_heap_into_t heap, walker_block_info_t b, void *user)
{
    sgtor_left_t *l = user;
    if ((uintptr_t)heap.start < l->lo || (uintptr_t)heap.start >= l->hi || !b.used) return true;
    if (l->n < l->max) l->out[l->n] = (uint32_t)b.size;
    l->n++;
    return true;
}
size_t sgtor_region_left_sizes(uint32_t *out, size_t max)
{
    if (!atomic_load(&R.on)) return 0;
    sgtor_left_t l = { out, max, 0, R.lo, R.hi };
    heap_caps_walk(SGTOR_CAP_OWN, left_walker, &l);
    return l.n;
}

/* Stack high-water marks of Tor's threads (#131, report only): one entry per
 * task of Tor (registered name, or a stack in the region): its name (cut to
 * FreeRTOS's length), its stack block's bytes, the fewest bytes it ever had
 * free (FreeRTOS high-water mark: untouched bytes, so a large untouched frame
 * hides depth: never size a stack from it), 1 if the stack is in the region.
 * Returns the entries written; 0 without FreeRTOS trace facility. */
typedef struct {
    char name[16];
    uint32_t stack_bytes;
    uint32_t min_free;
    uint32_t in_region;
} sgtor_stack_mark_t;

size_t sgtor_region_stack_marks(sgtor_stack_mark_t *out, size_t max)
{
    size_t k = 0;
#if CONFIG_FREERTOS_USE_TRACE_FACILITY
    static TaskStatus_t tasks[64];
    UBaseType_t n = uxTaskGetSystemState(tasks, 64, NULL);
    for (UBaseType_t i = 0; i < n && k < max; i++) {
        uint8_t *stack = (uint8_t *)xTaskGetStackStart(tasks[i].xHandle);
        bool region = stack && in_region(stack);
        if (!region && !tor_thread(tasks[i].pcTaskName)) continue;
        sgtor_stack_mark_t *m = &out[k++];
        memset(m, 0, sizeof *m);
        strncpy(m->name, tasks[i].pcTaskName, sizeof m->name - 1);
        m->stack_bytes = stack && esp_ptr_external_ram(stack) ? (uint32_t)heap_caps_get_allocated_size(stack) : 0;
        m->min_free = (uint32_t)tasks[i].usStackHighWaterMark * (uint32_t)sizeof(StackType_t);
        m->in_region = region ? 1 : 0;
    }
#else
    (void)out; (void)max;
#endif
    return k;
}

/* #113's call, kept: the region's figures in the old fields (no places since #130). */
esp_err_t simplego_tor_arena_stats(simplego_tor_arena_stats_t *out)
{
    if (!out) return ESP_ERR_INVALID_ARG;
    memset(out, 0, sizeof *out);
    simplego_tor_region_stats_t s;
    esp_err_t rc = simplego_tor_region_stats(&s);
    if (rc != ESP_OK) return rc;
    out->len = s.len;
    out->used = s.used;
    out->peak = s.peak;
    out->largest_free = s.largest_free;
    out->refused = s.refused;
    out->blocks = s.blocks;
    out->refused_size = s.refused_size;
    out->biggest = s.biggest;
    return ESP_OK;
}

/* A start begins: the start's peak restarts at what is in use now (what Tor
 * kept from an earlier start of this boot: counted). */
void sgtor_arena_begin(void)
{
    atomic_store(&R.begun, true);
    if (!atomic_load(&R.on)) return;
    size_t used = used_now();
    atomic_fetch_add(&R.starts, 1);
    atomic_store(&R.used_at_start, used);
    atomic_store(&R.peak, used);
    if (atomic_load(&R.starts) > 1 && used > 0) atomic_fetch_add(&R.not_empty_at_start, 1);
    if (free_now() >= SGTOR_REGION_RESERVE + SGTOR_REGION_REARM) atomic_store(&R.below, false);
}

/* ---- #113/#114's place interface: unused since #130 ---------------------- */
/* The archive's older code asks for the places only with a threshold; 0
 * means none (everything is in the one heap). Kept so that an older archive
 * still links: it then allocates as without a region. */
typedef struct {
    uint32_t size, used_after, made_ms, freed_ms;
    uint8_t step, place;
    char task[16];
} sgtor_arena_block_t;

size_t sgtor_arena_threshold(void) { return 0; }
size_t sgtor_arena_text_min(void) { return (size_t)2u * 1024u * 1024u; }
void sgtor_arena_bounds(uintptr_t *lo, uintptr_t *hi) { *lo = R.lo; *hi = R.hi; }
void *sgtor_arena_alloc(size_t bytes, size_t align, uint8_t step) { (void)bytes; (void)align; (void)step; return NULL; }
void sgtor_arena_free(void *p) { (void)p; }
void *sgtor_arena_realloc(void *p, size_t bytes, uint8_t step) { (void)p; (void)bytes; (void)step; return NULL; }
size_t sgtor_arena_largest_free(void) { return 0; }
unsigned sgtor_arena_history(sgtor_arena_block_t *out, unsigned max, uint32_t *starts, uint32_t *not_empty)
{
    (void)out; (void)max;
    if (starts) *starts = (uint32_t)atomic_load(&R.starts);
    if (not_empty) *not_empty = (uint32_t)atomic_load(&R.not_empty_at_start);
    return 0;
}
