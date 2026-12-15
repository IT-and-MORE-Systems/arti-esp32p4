/* #113 (LAB ONLY): the arena on the desk board (#114: with its layout fields). The region comes from one
 * reserved block taken at boot before the Phone-like heap is made (lab112.c),
 * and is handed to Tor with the product call simplego_tor_set_arena(). Rows:
 * the region's figures (simplego_tor_arena_stats) and its most recent blocks
 * (size, session step, task, made and freed ms; no addresses). None of this is
 * in the Tor archive or the component's default path. */
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "simplego_tor_start.h"

#define PS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT)

/* Mirrors sg_tor_arena.c's block record. */
typedef struct {
    uint32_t size, used_after, made_ms, freed_ms;
    uint8_t step;
    uint8_t place;   /* #114: 0 text, 1 or 2 list */
    char task[16];
} lab_arena_block_t;
extern unsigned sgtor_arena_history(lab_arena_block_t *out, unsigned max, uint32_t *starts, uint32_t *not_empty);

static bool region_set;

/* Reserve `len` bytes of PSRAM (16-byte aligned) and give them to Tor. */
int lab_arena_reserve(size_t len)
{
    size_t largest_before = heap_caps_get_largest_free_block(PS);
    void *base = heap_caps_aligned_alloc(16, len, PS);
    esp_err_t rc = base ? simplego_tor_set_arena(base, len) : ESP_ERR_NO_MEM;
    region_set = rc == ESP_OK;
    simplego_tor_arena_stats_t s = {0};
    (void)simplego_tor_arena_stats(&s);
    printf("SG113 {\"event\":\"arena_set\",\"rc\":%d,\"len\":%u,\"largest_free\":%u,\"largest_before\":%u,"
           "\"psram_free_after\":%u,\"min_bytes\":%u}\n", (int)rc, (unsigned)len, (unsigned)s.largest_free,
           (unsigned)largest_before, (unsigned)heap_caps_get_free_size(PS), (unsigned)SIMPLEGO_TOR_ARENA_MIN_BYTES);
    return (int)rc;
}

void lab_arena_row(const char *tag)
{
    if (!region_set) return;
    simplego_tor_arena_stats_t s = {0};
    (void)simplego_tor_arena_stats(&s);
    printf("SG113 {\"event\":\"arena\",\"tag\":\"%s\",\"ms\":%" PRId64 ",\"len\":%u,\"used\":%u,\"peak\":%u,"
           "\"largest_free\":%u,\"refused\":%u,\"blocks\":%u,\"refused_size\":%u,\"biggest\":%u,"
           "\"psram_largest_outside\":%u,\"psram_free_outside\":%u,\"text_len\":%u,\"list_len\":%u,"
           "\"text_peak\":%u,\"list_peak\":%u,\"busy_refused\":%u}\n", tag, esp_timer_get_time() / 1000,
           (unsigned)s.len, (unsigned)s.used, (unsigned)s.peak, (unsigned)s.largest_free, (unsigned)s.refused,
           (unsigned)s.blocks, (unsigned)s.refused_size, (unsigned)s.biggest,
           (unsigned)heap_caps_get_largest_free_block(PS), (unsigned)heap_caps_get_free_size(PS),
           (unsigned)s.text_len, (unsigned)s.list_len, (unsigned)s.text_peak, (unsigned)s.list_peak,
           (unsigned)s.busy_refused);
}

/* The most recent region blocks, one row each. */
void lab_arena_history(const char *tag)
{
    if (!region_set) return;
    static lab_arena_block_t b[32];
    uint32_t starts = 0, not_empty = 0;
    unsigned n = sgtor_arena_history(b, 32, &starts, &not_empty);
    printf("SG113 {\"event\":\"arena_starts\",\"tag\":\"%s\",\"starts\":%u,\"not_empty_at_start\":%u,\"blocks\":%u}\n",
           tag, (unsigned)starts, (unsigned)not_empty, n);
    for (unsigned i = 0; i < n; i++) {
        printf("SG113 {\"event\":\"arena_block\",\"tag\":\"%s\",\"size\":%u,\"used_after\":%u,\"step\":%u,\"task\":\"%.15s\","
               "\"made_ms\":%u,\"freed_ms\":%u,\"place\":%u}\n", tag, (unsigned)b[i].size, (unsigned)b[i].used_after, (unsigned)b[i].step,
               b[i].task, (unsigned)b[i].made_ms, (unsigned)b[i].freed_ms, (unsigned)b[i].place);
    }
}
