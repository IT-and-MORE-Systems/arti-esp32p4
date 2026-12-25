/* lab169.c - #169 lab: a stop aimed at a phase of the start or at a place in Tor's
 * work, and parts of the fix switched off for a comparison.
 *
 * Console "torstopat WHERE N SAVE RESTART" (runs on the Tor job worker):
 *   WHERE    a phase's name (dir_consensus, dir_certs, dir_microdescs,
 *            first_circuit, relay_connect, dir_stored, ...): N ms after it began;
 *            or a place: N passes are let through before the stop:
 *            @cons_parse @cert_parse @md_parse @md_store @snap_sort @snap_collect
 *            @slot_cons @slot @slot_index @slot_read @compact @compact_sync @compact_read
 *            or @start (#170): Tor is started here, the stop comes N ms after that call
 *   SAVE     1: a forced save is asked for first (needs READY)
 *   RESTART  1: simplego_tor_start() after the wipe
 * Row SG169 {"event":"stop_at",...} after the rows of the stop and the wipe.
 * Console "torstopoff B": 1 the looks, 2 the freeing of ended threads, 4 the
 * wakes, 8 the early store of the Guard state of #169 are off (0: all on).
 * Console "torstopprof 0|1": sample where Tor's threads are from the stop to "stopped":
 * rows P169 core ms task pc ra calls... (addresses of this image, addr2line).
 * Console "torlongest" (#170): the longest run of each measured piece of work and of
 * each kind of Arti's task polls since the last call (rows "longest"); the first call begins.
 */
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "riscv/rvruntime-frames.h"
#include "simplego_tor.h"
#include "simplego_tor_start.h"
#include "simplego_tor_status.h"

extern int lab_region_wipe(const char *tag);
extern void lab_arena_row(const char *tag);
extern void tor_stopped_poll(int64_t t, int64_t stopped, const char *after);
extern void sgtor_lab_aim(uint8_t place, uint32_t skip);
extern bool sgtor_lab_aim_hit(void);
extern void sgtor_lab_stop_off(uint8_t bits);
extern size_t sgtor_lab_stop_trace(char *out, size_t n);
extern void sgtor_threads_reap_off(bool on);
extern unsigned sgtor_threads_reaped(void);
extern void sgtor_lab_save_now(void);
extern void sgtor_lab_longest(void);

static char s_where[24];
static uint32_t s_n;
static bool s_save, s_again;
static uint8_t s_off;

/* The sampler: one small task per core above everything of Tor and the load. It takes the list of Tor's threads once,
 * then only reads their saved frames (uxTaskGetSystemState measures every stack each time: it took 70 % of the CPU and
 * made a stop of 20 s in P169c). A thread that did not move since its last sample is not noted again. */
#define SAMPLES 420
#define CALLS 14
typedef struct { uint16_t ms; uint8_t core, prio; char name[8]; uint32_t pc, ra, call[CALLS]; } sample_t;
static sample_t *s_smp;
static volatile uint32_t s_smp_n;
static volatile bool s_smp_run;
static int64_t s_smp_t0;
static bool s_prof;

static bool code(uint32_t a) { return a >= 0x40000000u && a < 0x40800000u && (a & 1) == 0; }

typedef struct { TaskHandle_t h; uint32_t base, last_sp, last_pc; uint8_t prio; char name[8]; } watch_t;
static watch_t s_w[16];
static unsigned s_wn;
static volatile bool s_smp_full;

static void sampler(void *arg)
{
    int core = (int)(intptr_t)arg;
    vTaskDelay(1 + core * 7);
    while (s_smp_run && !s_smp_full) {
        for (unsigned i = 0; i < s_wn; i++) {
            watch_t *t = &s_w[i];
            if (t->h == xTaskGetCurrentTaskHandleForCore(!core)) continue;
            uint32_t sp = *(volatile uint32_t *)t->h;
            if (sp < t->base || sp - t->base > 256 * 1024 || (sp & 3)) continue;   /* ended: its block is Tor's memory again */
            const RvExcFrame *f = (const RvExcFrame *)sp;
            if (sp == t->last_sp && (uint32_t)f->mepc == t->last_pc) continue;
            t->last_sp = sp; t->last_pc = f->mepc;
            uint32_t k = __atomic_fetch_add(&s_smp_n, 1, __ATOMIC_RELAXED);
            if (k >= SAMPLES) { s_smp_full = true; break; }
            sample_t *o = &s_smp[k];
            o->ms = (uint16_t)((esp_timer_get_time() - s_smp_t0) / 1000); o->core = (uint8_t)core; o->prio = t->prio;
            memcpy(o->name, t->name, sizeof o->name);
            o->pc = f->mepc; o->ra = f->ra;
            const uint32_t *w = (const uint32_t *)(sp + sizeof(RvExcFrame));
            for (int c = 0, j = 0; j < 700 && c < CALLS; j++) if (code(w[j]) && (c == 0 || o->call[c - 1] != w[j])) o->call[c++] = w[j];
        }
        vTaskDelay(15);
    }
    vTaskDelete(NULL);
}

static void prof_start(void)
{
    if (!s_prof || !(s_smp = heap_caps_calloc(SAMPLES, sizeof(sample_t), MALLOC_CAP_SPIRAM))) return;
    TaskStatus_t *st = heap_caps_malloc(64 * sizeof *st, MALLOC_CAP_SPIRAM);
    if (!st) return;
    UBaseType_t n = uxTaskGetSystemState(st, 64, NULL);
    s_wn = 0;
    for (UBaseType_t i = 0; i < n && s_wn < 16; i++) if (strncmp(st[i].pcTaskName, "tor-", 4) == 0) {
        watch_t *t = &s_w[s_wn++];
        *t = (watch_t){ .h = st[i].xHandle, .base = (uint32_t)st[i].pxStackBase, .prio = (uint8_t)st[i].uxCurrentPriority };
        snprintf(t->name, sizeof t->name, "%u%.5s", (unsigned)(s_wn - 1), st[i].pcTaskName + 4);
    }
    free(st);
    s_smp_n = 0; s_smp_full = false; s_smp_run = true; s_smp_t0 = esp_timer_get_time();
    for (intptr_t c = 0; c < 2; c++) xTaskCreatePinnedToCore(sampler, "lab169", 3072, (void *)c, 12, NULL, (BaseType_t)c);
}

static void prof_end(void)
{
    if (!s_smp) return;
    s_smp_run = false; vTaskDelay(40);
    uint32_t n = s_smp_n < SAMPLES ? s_smp_n : SAMPLES;
    printf("SG169 {\"event\":\"prof\",\"samples\":%u}\n", (unsigned)n);
    for (uint32_t k = 0; k < n; k++) {
        const sample_t *o = &s_smp[k];
        printf("P169 %u %u %s/%u %lx %lx", o->core, o->ms, o->name, o->prio, (unsigned long)o->pc, (unsigned long)o->ra);
        for (int c = 0; c < CALLS && o->call[c]; c++) printf(" %lx", (unsigned long)o->call[c]);
        printf("\n");
    }
    free(s_smp); s_smp = NULL;
}

static const struct { const char *name; uint8_t place; } PLACES[] = {
    { "@cons_parse", 1 }, { "@cert_parse", 2 }, { "@md_parse", 3 }, { "@md_store", 4 }, { "@snap_sort", 5 },
    { "@snap_collect", 16 }, { "@slot_cons", 17 }, { "@slot", 18 }, { "@slot_index", 19 }, { "@slot_read", 20 },
    { "@compact", 22 }, { "@compact_sync", 23 }, { "@compact_read", 24 },
};

bool lab169_line(const char *line, uint8_t *job)
{
    unsigned n = 0; int save = 0, again = 0; char w[24] = "";
    if (strncmp(line, "torstopoff ", 11) == 0) {
        s_off = (uint8_t)atoi(line + 11);
        sgtor_lab_stop_off(s_off);
        sgtor_threads_reap_off((s_off & 2) != 0);
        printf("SG169 {\"event\":\"stop_off\",\"bits\":%u}\n", s_off);
        return true;
    }
    if (strncmp(line, "torstopprof ", 12) == 0) { s_prof = atoi(line + 12) != 0; printf("SG169 {\"event\":\"stop_prof\",\"on\":%d}\n", s_prof); return true; }
    if (strcmp(line, "torlongest") == 0) { *job = 39; return true; }
    if (sscanf(line, "torstopat %23s %u %d %d", w, &n, &save, &again) != 4) return false;
    strcpy(s_where, w); s_n = n; s_save = save != 0; s_again = again != 0;
    *job = 38;
    return true;
}

void lab170_longest(void) { sgtor_lab_longest(); }

void lab169_stop_at(void)
{
    int64_t t0 = esp_timer_get_time(), from = 0;
    uint8_t place = 0;
    for (size_t i = 0; i < sizeof PLACES / sizeof PLACES[0]; i++) if (strcmp(s_where, PLACES[i].name) == 0) place = PLACES[i].place;
    printf("SG169 {\"event\":\"stop_at_armed\",\"where\":\"%s\",\"n\":%u,\"save\":%d,\"off\":%u,\"ms\":%" PRId64 "}\n", s_where, (unsigned)s_n, s_save, s_off, t0 / 1000);
    if (place) sgtor_lab_aim(place, s_n);
    if (s_save) sgtor_lab_save_now();
    sg_tor_status_public_t s;
    bool hit = false;
    int want = -1, was = -1;
    bool begin = strcmp(s_where, "@start") == 0;
    if (begin) { from = esp_timer_get_time(); printf("SG169 {\"event\":\"stop_at_start\",\"rc\":%d}\n", simplego_tor_start()); }
    for (int p = 0; p < 40 && want < 0; p++) if (strcmp(simplego_tor_phase_name((sg_tor_phase_t)p), s_where) == 0) want = p;
    while (!hit && esp_timer_get_time() - t0 < 1200000000) {
        if (place) {
            hit = sgtor_lab_aim_hit();
        } else if (begin) {
            hit = esp_timer_get_time() - from >= (int64_t)s_n * 1000;
        } else {
            simplego_tor_status_public(&s);
            bool in = strcmp(simplego_tor_phase_name((sg_tor_phase_t)s.phase), s_where) == 0;
            if (in && !from) from = esp_timer_get_time();
            if (!in && from) { printf("SG169 {\"event\":\"stop_at_left\",\"ran_ms\":%" PRId64 "}\n", (esp_timer_get_time() - from) / 1000); hit = true; break; }
            hit = from && esp_timer_get_time() - from >= (int64_t)s_n * 1000;
            /* Over between two looks: stop in the phase after it (the row's "phase" tells). */
            if (!from && was >= 0 && was < want && (int)s.phase > want) hit = true;
            was = (int)s.phase;
        }
        if (!hit) vTaskDelay(place ? 1 : 5);
    }
    if (place) sgtor_lab_aim(0, 0);
    simplego_tor_status_public(&s);
    const char *at = simplego_tor_phase_name((sg_tor_phase_t)s.phase);
    if (!hit) { printf("SG169 {\"event\":\"stop_at_missed\",\"phase\":\"%s\"}\n", at); return; }
    unsigned reaped = sgtor_threads_reaped();
    prof_start();
    int64_t t1 = esp_timer_get_time();
    int rc = sgtor_start_cancel(10000);
    int64_t t2 = esp_timer_get_time();
    tor_stopped_poll(t1, t2, "stop_at");
    int64_t t3 = esp_timer_get_time();
    s_smp_run = false;
    char *trace = heap_caps_calloc(1, 2048, MALLOC_CAP_SPIRAM);
    if (trace) (void)sgtor_lab_stop_trace(trace, 2048);
    int wipe = lab_region_wipe("stop_at");
    printf("SG169 {\"event\":\"stop_at\",\"where\":\"%s\",\"n\":%u,\"phase\":\"%s\",\"off\":%u,\"stop_rc\":%d,\"stop_ms\":%" PRId64
           ",\"stopped_ms\":%" PRId64 ",\"reaped\":%u,\"wipe_rc\":%d,\"ms\":%" PRId64 ",\"ran_at_stop\":%s}\n", s_where, (unsigned)s_n, at, s_off, rc,
           (t2 - t1) / 1000, (t3 - t1) / 1000, sgtor_threads_reaped() - reaped, wipe, t1 / 1000, trace && trace[0] ? trace : "[]");
    free(trace);
    prof_end();
    lab_arena_row("stop_at");
    if (s_again) printf("SG169 {\"event\":\"stop_at_restart\",\"rc\":%d}\n", simplego_tor_start());
}
