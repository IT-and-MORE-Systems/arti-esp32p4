/* #131 host harness: forced in front of every file (gcc -include). ESP-IDF's
 * heap_caps*.c are written for the target; their host build (no
 * MULTI_HEAP_FREERTOS) lacks these few definitions. Locks are not needed:
 * the tests run on one thread. */
#pragma once
#include <stdarg.h>
#include <inttypes.h>
#include <stdbool.h>
#include <stddef.h>
typedef int multi_heap_lock_t;
#define MULTI_HEAP_ADD_BLOCK_OWNER_OFFSET(HEAD) (HEAD)
#define MULTI_HEAP_REMOVE_BLOCK_OWNER_OFFSET(HEAD) (HEAD)
#define MULTI_HEAP_ADD_BLOCK_OWNER_SIZE(SIZE) (SIZE)
#define MULTI_HEAP_REMOVE_BLOCK_OWNER_SIZE(SIZE) (SIZE)
#define MULTI_HEAP_BLOCK_OWNER_SIZE() 0
#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#ifndef MIN
#define MIN(a, b) ((a) < (b) ? (a) : (b))
#endif
#ifndef MAX
#define MAX(a, b) ((a) > (b) ? (a) : (b))
#endif
/* esp_hw_support/heap_align_hw.c: only DMA and cache alignment, not used here. */
static inline void esp_heap_adjust_alignment_to_hw(size_t *a, size_t *s, uint32_t *c) { (void)a; (void)s; (void)c; }
