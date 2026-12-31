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
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "simplego_tor_start.h"

/* #130: the device's PSRAM heap only (it has MALLOC_CAP_DEFAULT, Tor's region has not): never Tor's region. */
#define PS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT | MALLOC_CAP_DEFAULT)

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

void lab_region_row(const char *tag);
void lab_region131_rows(const char *tag);
void lab_region141_rows(const char *tag);
void lab_label_rows(const char *tag);
void lab_arena_row(const char *tag)
{
    if (!region_set) return;
    lab_region_row(tag);
    lab_region131_rows(tag);
    lab_region141_rows(tag);
    lab_label_rows(tag);   /* #145 */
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

/* #130: the one region (all of Tor): its figures, Tor's stacks in and out of
 * it, every other task's stack found in it, and the block bytes in it that are
 * not Tor's (`foreign`, expected 0; no names, no addresses). */
extern void sgtor_region_stacks(int64_t out[5]);
void lab_region_row(const char *tag)
{
    if (!region_set) return;
    simplego_tor_region_stats_t s = {0};
    (void)simplego_tor_region_stats(&s);
    int64_t st[5];
    sgtor_region_stacks(st);
    /* The device's PSRAM heap alone (PS carries MALLOC_CAP_DEFAULT: the region is not counted). */
    size_t ps_out = heap_caps_get_free_size(PS);
    printf("SG130 {\"event\":\"region\",\"tag\":\"%s\",\"ms\":%" PRId64 ",\"len\":%u,\"used\":%u,\"peak\":%u,"
           "\"peak_boot\":%u,\"largest_free\":%u,\"blocks\":%u,\"free_blocks\":%u,\"refused\":%u,\"refused_size\":%u,"
           "\"biggest\":%u,\"below_reserve\":%u,\"reserve\":%u,\"escaped\":%u,\"escaped_bytes\":%u,\"escaped_live\":%u,"
           "\"starts\":%u,\"used_at_start\":%u,\"stacks\":[%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64 "],"
           "\"tor_block_bytes\":%u,\"all_block_bytes\":%u,\"foreign\":%" PRId64 ","
           "\"psram_free_outside\":%u,\"internal_free\":%u,\"internal_lowest\":%u}\n",
           tag, esp_timer_get_time() / 1000, (unsigned)s.len, (unsigned)s.used, (unsigned)s.peak,
           (unsigned)s.peak_since_boot, (unsigned)s.largest_free, (unsigned)s.blocks, (unsigned)s.free_blocks,
           (unsigned)s.refused, (unsigned)s.refused_size, (unsigned)s.biggest, (unsigned)s.below_reserve,
           (unsigned)s.reserve, (unsigned)s.escaped, (unsigned)s.escaped_bytes, (unsigned)s.escaped_live,
           (unsigned)s.starts, (unsigned)s.used_at_start, st[0], st[1], st[2], st[3], st[4],
           (unsigned)s.tor_block_bytes, (unsigned)s.all_block_bytes,
           (int64_t)s.all_block_bytes - (int64_t)s.tor_block_bytes - (st[1] > 0 ? st[1] : 0),
           (unsigned)ps_out,
           (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
           (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
}

/* #131: the region's overhead next to Tor's bytes, and the stack high-water
 * marks of Tor's threads (report only: never size a stack from them). */
typedef struct { char name[16]; uint32_t stack_bytes, min_free, in_region; } lab_stack_mark_t;
extern size_t sgtor_region_overhead(int64_t *out, size_t n);
extern size_t sgtor_region_foreign(int64_t out[4]);   /* #133 */
extern size_t sgtor_region_large_row(int64_t *out, size_t n);   /* #133 */
extern size_t sgtor_region_stack_marks(lab_stack_mark_t *out, size_t max);
extern size_t sgtor_region_left_sizes(uint32_t *out, size_t max);
void lab_region131_rows(const char *tag)
{
    if (!region_set) return;
    /* #133: `foreign` read at one moment, and the large place. */
    int64_t fx[4] = {0}, lg[18] = {0};
    if (sgtor_region_foreign(fx) == 4 && sgtor_region_large_row(lg, 18) == 18) {
        printf("SG133 {\"event\":\"region133\",\"tag\":\"%s\",\"ms\":%" PRId64 ",\"foreign\":%" PRId64
               ",\"foreign_exact\":%" PRId64 ",\"foreign_tries\":%" PRId64 ",\"stack_bytes\":%" PRId64
               ",\"large_len\":%" PRId64 ",\"large_free\":%" PRId64 ",\"large_largest\":%" PRId64
               ",\"large_live_n\":%" PRId64 ",\"large_live\":%" PRId64 ",\"large_live_peak\":%" PRId64
               ",\"large_in_small\":%" PRId64 ",\"small_in_large\":%" PRId64 ",\"large_refused\":%" PRId64
               ",\"large_min\":%" PRId64 ",\"large_last\":[%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64
               ",%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64 "],\"internal_free\":%u,\"internal_lowest\":%u,"
               "\"internal_largest\":%u}\n",
               tag, esp_timer_get_time() / 1000, fx[0], fx[1], fx[2], fx[3], lg[0], lg[1], lg[2], lg[3], lg[4],
               lg[5], lg[6], lg[7], lg[8], lg[9], lg[10], lg[11], lg[12], lg[13], lg[14], lg[15], lg[16], lg[17],
               (unsigned)heap_caps_get_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
               (unsigned)heap_caps_get_minimum_free_size(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT),
               (unsigned)heap_caps_get_largest_free_block(MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT));
    }
    int64_t o[10] = {0};
    if (sgtor_region_overhead(o, 10) == 10) {
        printf("SG131 {\"event\":\"region_overhead\",\"tag\":\"%s\",\"ms\":%" PRId64 ",\"len\":%" PRId64
               ",\"heap_meta\":%" PRId64 ",\"used_blocks_bytes\":%" PRId64 ",\"tor_block_bytes\":%" PRId64
               ",\"free\":%" PRId64 ",\"largest_free\":%" PRId64 ",\"free_blocks\":%" PRId64
               ",\"frag_permille\":%" PRId64 ",\"used_blocks\":%" PRId64 ",\"wipes\":%" PRId64 "}\n",
               tag, esp_timer_get_time() / 1000, o[0], o[1], o[2], o[3], o[4], o[5], o[6], o[7], o[8], o[9]);
    }
    static lab_stack_mark_t m[40];
    size_t n = sgtor_region_stack_marks(m, 40);
    printf("SG131 {\"event\":\"tor_stacks\",\"tag\":\"%s\",\"n\":%u,\"threads\":[", tag, (unsigned)n);
    for (size_t i = 0; i < n; i++) {
        printf("%s[\"%.15s\",%u,%u,%u]", i ? "," : "", m[i].name, (unsigned)m[i].stack_bytes, (unsigned)m[i].min_free,
               (unsigned)m[i].in_region);
    }
    printf("]}\n");
}

/* #141: the two zones, the caller tags of requests of 64 KiB or more, the
 * owner of the largest live block, and (after a stop) the blocks a start left
 * behind, grouped by caller. Code addresses of the image only (resolve with
 * experiments/arti-p4-desk/tags141.py against the image's ELF); sizes, counts
 * and ms; no data, no data addresses. */
typedef struct {
    uint32_t a[6];
    char task[12];
    uint32_t n, live, max_size, max_life_ms, last_life_ms, last_size, bytes_kib, changed;
} lab_tag_site_t;
typedef struct { uint32_t a[4]; uint32_t n, bytes, min, max; } lab_leak_group_t;
extern size_t sgtor_region_zones(int64_t *out, size_t n);
extern size_t sgtor_tag_site(unsigned i, lab_tag_site_t *out, bool mark);
extern size_t sgtor_tag_owner(int64_t *out, size_t n);
extern size_t sgtor_leak_groups(lab_leak_group_t *out, size_t max, uint32_t *total, uint32_t *bytes);
void lab_region141_rows(const char *tag)
{
    if (!region_set) return;
    int64_t z[12] = {0}, o[11] = {0};
    if (sgtor_region_zones(z, 12) == 12 && sgtor_tag_owner(o, 11) == 11) {
        printf("SG141 {\"event\":\"zones\",\"tag\":\"%s\",\"ms\":%" PRId64 ",\"zones\":%" PRId64 ",\"large_len\":%" PRId64
               ",\"small_len\":%" PRId64 ",\"min\":%" PRId64 ",\"large_free\":%" PRId64 ",\"large_largest\":%" PRId64
               ",\"small_free\":%" PRId64 ",\"small_largest\":%" PRId64 ",\"large_in_small\":%" PRId64 ",\"small_in_large\":%" PRId64
               ",\"stack_in_large\":%" PRId64 ",\"large_refused\":%" PRId64 ",\"tags\":[%" PRId64 ",%" PRId64 ",%" PRId64 ",%" PRId64
               ",%" PRId64 "],\"owner\":[%" PRId64 ",%" PRId64 ",%" PRId64 "],\"largest_used\":%" PRId64 ",\"left_tags\":[%" PRId64
               ",%" PRId64 "]}\n", tag, esp_timer_get_time() / 1000, z[0], z[1], z[2], z[3], z[4], z[5], z[6], z[7], z[8], z[9], z[10],
               z[11], o[0], o[1], o[2], o[3], o[4], o[5], o[6], o[7], o[8], o[9], o[10]);
    }
    /* One row per site with new requests since its last row. */
    lab_tag_site_t t;
    size_t n = sgtor_tag_site(0, NULL, false);
    for (unsigned i = 0; i < n; i++) {
        memset(&t, 0, sizeof t);
        sgtor_tag_site(i, &t, false);
        if (!t.changed) continue;
        sgtor_tag_site(i, &t, true);
        printf("SG141 {\"event\":\"tag_site\",\"tag\":\"%s\",\"site\":%u,\"task\":\"%.11s\",\"n\":%u,\"live\":%u,"
               "\"max_size\":%u,\"last_size\":%u,\"kib\":%u,\"max_life_ms\":%u,\"last_life_ms\":%u,"
               "\"at\":[\"%08" PRIx32 "\",\"%08" PRIx32 "\",\"%08" PRIx32 "\",\"%08" PRIx32 "\",\"%08" PRIx32 "\",\"%08" PRIx32 "\"]}\n",
               tag, i, t.task, (unsigned)t.n, (unsigned)t.live, (unsigned)t.max_size, (unsigned)t.last_size, (unsigned)t.bytes_kib,
               (unsigned)t.max_life_ms, (unsigned)t.last_life_ms, t.a[0], t.a[1], t.a[2], t.a[3], t.a[4], t.a[5]);
    }
}
/* #145: activity labels. One row per activity with requests since the start:
 * requests, KiB, live blocks and bytes, peak, what it held at the region's
 * peak, refusals and the largest refused size; and the last refused requests
 * with their activity. Sizes and counts only. */
typedef struct { uint32_t req, kib, live_n, live_b, peak_b, at_peak_b, refused, refused_max, req_max, at_peak_n, at_peak_cls[4]; } lab_label_row_t;
extern int sgtor_label_row(unsigned a, lab_label_row_t *out);
extern size_t sgtor_label_refusals(uint32_t *out, size_t max, uint32_t misc[3]);
static const char *const lab_act[16] = { "none", "download", "decode", "parse", "netdir_build", "refresh_apply", "netdir_swap",
                                         "save", "compact", "store", "circuit", "start", "idle", "ring", "guards", "act15" };
void lab_label_rows(const char *tag)
{
    if (!region_set) return;
    lab_label_row_t r;
    for (unsigned a = 0; a < 16; a++) {
        if (!sgtor_label_row(a, &r)) return;   /* labels off */
        if (!r.req && !r.live_n && !r.refused) continue;
        printf("SG145 {\"event\":\"act\",\"tag\":\"%s\",\"ms\":%" PRId64 ",\"act\":\"%s\",\"req\":%u,\"kib\":%u,\"live_n\":%u,"
               "\"live_b\":%u,\"peak_b\":%u,\"at_peak_b\":%u,\"refused\":%u,\"refused_max\":%u,\"req_max\":%u,\"at_peak_n\":%u,\"at_peak_cls\":[%u,%u,%u,%u]}\n", tag, esp_timer_get_time() / 1000,
               lab_act[a], (unsigned)r.req, (unsigned)r.kib, (unsigned)r.live_n, (unsigned)r.live_b, (unsigned)r.peak_b,
               (unsigned)r.at_peak_b, (unsigned)r.refused, (unsigned)r.refused_max, (unsigned)r.req_max,
               (unsigned)r.at_peak_n, (unsigned)r.at_peak_cls[0], (unsigned)r.at_peak_cls[1], (unsigned)r.at_peak_cls[2], (unsigned)r.at_peak_cls[3]);
    }
    uint32_t log[16], misc[3];
    size_t n = sgtor_label_refusals(log, 16, misc);
    printf("SG145 {\"event\":\"act_misc\",\"tag\":\"%s\",\"lost\":%u,\"unknown_free\":%u,\"refusals\":%u,\"last\":[", tag,
           (unsigned)misc[0], (unsigned)misc[1], (unsigned)misc[2]);
    for (size_t i = 0; i < n; i++) printf("%s[%u,\"%s\"]", i ? "," : "", (unsigned)(log[i] >> 4), lab_act[log[i] & 15u]);
    printf("]}\n");
}

/* #150: generation tags. After a stop: the region's live blocks by the start
 * that made them and their activity (one row per group), and one summary row
 * (current start, blocks followed, frees of earlier starts' blocks, groups
 * that did not fit). Sizes and counts only. Nothing with generation tags off. */
typedef struct { uint32_t gen, act, n, bytes; } lab_gen_row_t;
extern size_t sgtor_label_gens(lab_gen_row_t *out, size_t max, uint32_t misc[4]);
void lab_gen_rows(const char *tag)
{
    if (!region_set) return;
    static lab_gen_row_t g[64];
    uint32_t misc[4];
    size_t k = sgtor_label_gens(g, 64, misc);
    if (!misc[0]) return;   /* off */
    for (size_t i = 0; i < k; i++)
        printf("SG150 {\"event\":\"gen\",\"tag\":\"%s\",\"now\":%u,\"gen\":%u,\"act\":\"%s\",\"n\":%u,\"bytes\":%u}\n", tag,
               (unsigned)misc[0], (unsigned)g[i].gen, lab_act[g[i].act & 15u], (unsigned)g[i].n, (unsigned)g[i].bytes);
    printf("SG150 {\"event\":\"gen_misc\",\"tag\":\"%s\",\"now\":%u,\"live\":%u,\"old_free\":%u,\"groups\":%u,\"not_listed\":%u}\n", tag,
           (unsigned)misc[0], (unsigned)misc[1], (unsigned)misc[2], (unsigned)k, (unsigned)misc[3]);
}

/* After a stop: what the start left, by caller (one row per group, at most 24). */
static void lab_leak_rows(const char *tag)
{
    static lab_leak_group_t g[24];
    uint32_t total = 0, bytes = 0;
    size_t k = sgtor_leak_groups(g, 24, &total, &bytes);
    printf("SG141 {\"event\":\"left_new\",\"tag\":\"%s\",\"blocks\":%u,\"bytes\":%u,\"groups\":%u}\n", tag,
           (unsigned)total, (unsigned)bytes, (unsigned)k);
    for (size_t i = 0; i < k; i++) {
        printf("SG141 {\"event\":\"left_group\",\"tag\":\"%s\",\"n\":%u,\"bytes\":%u,\"min\":%u,\"max\":%u,"
               "\"at\":[\"%08" PRIx32 "\",\"%08" PRIx32 "\",\"%08" PRIx32 "\",\"%08" PRIx32 "\"]}\n", tag, (unsigned)g[i].n,
               (unsigned)g[i].bytes, (unsigned)g[i].min, (unsigned)g[i].max, g[i].a[0], g[i].a[1], g[i].a[2], g[i].a[3]);
    }
}

/* #182: what the last wipe was refused for, and how long it waited (sg_tor_arena.c). */
extern uint32_t sgtor_region_wipe_why(uint32_t *waited_ms);
extern const char *sgtor_region_wipe_reason(uint32_t why);
/* #131: the secure wipe after a stop (simplego_tor_region_wipe). */
int lab_region_wipe(const char *tag)
{
    if (!region_set) return -1;
    simplego_tor_region_wipe_t w;
    int64_t t = esp_timer_get_time();
    esp_err_t rc = simplego_tor_region_wipe(&w);
    uint32_t waited = 0, why = sgtor_region_wipe_why(&waited);
    printf("SG131 {\"event\":\"region_wipe\",\"tag\":\"%s\",\"rc\":%d,\"took_ms\":%" PRId64 ",\"len\":%u,"
           "\"wiped\":%u,\"metadata_free\":%u,\"free_blocks\":%u,\"left_blocks\":%u,\"left_bytes\":%u,"
           "\"not_wiped\":%u,\"escaped_live\":%u,\"threads_alive\":%u,\"intact\":%d,\"why\":\"%s\",\"running\":%u,\"waited_ms\":%u}\n", tag, (int)rc,
           (esp_timer_get_time() - t) / 1000, (unsigned)w.len, (unsigned)w.wiped, (unsigned)w.metadata_free,
           (unsigned)w.free_blocks, (unsigned)w.left_blocks, (unsigned)w.left_bytes, (unsigned)w.not_wiped,
           (unsigned)w.escaped_live, (unsigned)w.threads_alive, w.intact, sgtor_region_wipe_reason(why), (unsigned)why, (unsigned)waited);
    /* What is left: Tor's boot-time statics (sizes only). */
    static uint32_t sz[64];
    size_t n = sgtor_region_left_sizes(sz, 64);
    printf("SG131 {\"event\":\"region_left\",\"tag\":\"%s\",\"blocks\":%u,\"sizes\":[", tag, (unsigned)n);
    for (size_t i = 0; i < n && i < 64; i++) printf("%s%u", i ? "," : "", (unsigned)sz[i]);
    printf("]}\n");
    lab_leak_rows(tag);   /* #141 */
    lab_label_rows(tag);  /* #145: after the stop, live = what the start left, by activity */
    lab_gen_rows(tag);    /* #150: after the stop, live blocks by the start that made them */
    return (int)rc;
}

/* #182: simplego_tor_stopped() as it is now (console "torstopped"). */
bool lab_stopped_row(void)
{
    simplego_tor_stopped_t q;
    esp_err_t rc = simplego_tor_stopped(&q);
    printf("SG182 {\"event\":\"stopped_now\",\"rc\":%d,\"running\":%u,\"tasks\":%u,\"threads\":%u,\"dir_work\":%u}\n", (int)rc,
           (unsigned)q.running, (unsigned)q.tasks, (unsigned)q.threads, (unsigned)q.dir_work);
    return rc == ESP_OK;
}
/* #182: as a device should do it: refused, then asked again for up to 3 s. */
int lab_region_wipe_again(const char *tag)
{
    int64_t end = esp_timer_get_time() + 3000000;
    int rc = lab_region_wipe(tag);
    while (rc == ESP_ERR_INVALID_STATE && esp_timer_get_time() < end) {
        while (!lab_stopped_row() && esp_timer_get_time() < end) vTaskDelay(pdMS_TO_TICKS(100));
        rc = lab_region_wipe(tag);
    }
    return rc;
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
