/* #115 (LAB ONLY): a display-like CPU and PSRAM load, and a sampler of CPU
 * shares, Tor's stack high-water marks and the TCP receive window.
 *
 * dispload on [LV_US DRAW_US] | off
 *   A task at priority 4 (like LVGL's) and two at priority 3 (like its draw
 *   units) that draw a 480 x 800 RGB565 frame at up to 53 frames a second:
 *   each frame the priority-4 task works LV_US, hands each half of the frame
 *   to a draw task (one pass over 384,000 B of a PSRAM texture into a PSRAM
 *   draw buffer, then CPU work up to DRAW_US), waits for both and copies the
 *   frame (768,000 B, PSRAM to PSRAM). Paced with vTaskDelayUntil at 19 ms; a
 *   frame that takes longer starts the next at once.
 * cpusample on | off
 *   Every 200 ms: FreeRTOS run-time counters per task, grouped (Tor's runtime
 *   workers, the decoder, other Tor threads, the load, idle, the rest), the
 *   runtime workers' priority, the stack high-water mark of every task (kept
 *   as the lowest per name and stack size), and the TCP receive window of the
 *   busiest established connection (read inside lwIP's thread). One SG115
 *   "cpu" row every 2 s. No addresses or ports.
 * torstk [reset]: the stack table (SG115 "stack" rows).
 * torprio RT DEC FIXED: sgtor_lab_prio (255: the Kconfig value; 0: idle).
 * None of this is in the Tor archive or the component's default path. */
#include <inttypes.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "freertos/freertos_debug.h"
#include "lwip/tcpip.h"
#include "lwip/priv/tcp_priv.h"

/* #130: the device's PSRAM heap only (it has MALLOC_CAP_DEFAULT, Tor's region has not): never Tor's region. */
#define PS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT | MALLOC_CAP_DEFAULT)
#define FB_BYTES (480u * 800u * 2u)

extern void sgtor_lab_prio(uint32_t rt, uint32_t dec, uint32_t fixed_timeout);

/* ---- the load ---------------------------------------------------------- */
static uint8_t *tex, *fb_draw, *fb_front;
static volatile bool load_on;
static volatile uint32_t lv_us = 3000, draw_us = 15000;
static volatile uint32_t frames;
static SemaphoreHandle_t go[2], done;
static bool load_made;

static void burn_until(int64_t until)
{
    volatile uint32_t x = 1;
    while (esp_timer_get_time() < until) {
        for (int i = 0; i < 256; i++) x = x * 1664525u + 1013904223u;
    }
}

static void draw_task(void *arg)
{
    unsigned k = (unsigned)(uintptr_t)arg;
    uint32_t salt = 0x9e3779b9u * (k + 1);
    for (;;) {
        xSemaphoreTake(go[k], portMAX_DELAY);
        int64_t t0 = esp_timer_get_time();
        const uint32_t *src = (const uint32_t *)(tex + k * (FB_BYTES / 2));
        uint32_t *dst = (uint32_t *)(fb_draw + k * (FB_BYTES / 2));
        for (size_t i = 0; i < FB_BYTES / 8; i++) dst[i] = src[i] ^ salt;
        salt = salt * 1103515245u + 12345u;
        burn_until(t0 + draw_us);
        xSemaphoreGive(done);
    }
}

static void lv_task(void *arg)
{
    (void)arg;
    TickType_t last = xTaskGetTickCount();
    for (;;) {
        if (!load_on) { vTaskDelay(pdMS_TO_TICKS(50)); last = xTaskGetTickCount(); continue; }
        burn_until(esp_timer_get_time() + lv_us);
        xSemaphoreGive(go[0]);
        xSemaphoreGive(go[1]);
        xSemaphoreTake(done, portMAX_DELAY);
        xSemaphoreTake(done, portMAX_DELAY);
        memcpy(fb_front, fb_draw, FB_BYTES);
        frames++;
        if (xTaskDelayUntil(&last, pdMS_TO_TICKS(19)) == pdFALSE) last = xTaskGetTickCount();
    }
}

static void load_make(void)
{
    if (load_made) return;
    tex = heap_caps_malloc(FB_BYTES, PS);
    fb_draw = heap_caps_malloc(FB_BYTES, PS);
    fb_front = heap_caps_malloc(FB_BYTES, PS);
    if (!tex || !fb_draw || !fb_front) { puts("SG115 {\"event\":\"dispload_refused\",\"why\":\"memory\"}"); return; }
    for (size_t i = 0; i < FB_BYTES; i++) tex[i] = (uint8_t)(i * 31u);
    go[0] = xSemaphoreCreateBinary();
    go[1] = xSemaphoreCreateBinary();
    done = xSemaphoreCreateCounting(2, 0);
    xTaskCreate(draw_task, "lv_draw0", 4096, (void *)0, 3, NULL);
    xTaskCreate(draw_task, "lv_draw1", 4096, (void *)1, 3, NULL);
    xTaskCreate(lv_task, "lv_load", 4096, NULL, 4, NULL);
    load_made = true;
}

void lab115_dispload(const char *arg)
{
    if (strncmp(arg, "off", 3) == 0) { load_on = false; puts("SG115 {\"event\":\"dispload\",\"on\":false}"); return; }
    unsigned a = 0, b = 0;
    if (sscanf(arg, "on %u %u", &a, &b) == 2 && a <= 20000 && b <= 20000) { lv_us = a; draw_us = b; }
    load_make();
    if (!load_made) return;
    load_on = true;
    printf("SG115 {\"event\":\"dispload\",\"on\":true,\"lv_us\":%u,\"draw_us\":%u,\"frame_bytes\":%u,\"psram_free\":%u}\n",
           (unsigned)lv_us, (unsigned)draw_us, FB_BYTES, (unsigned)heap_caps_get_free_size(PS));
}

/* ---- TCP receive window, read inside lwIP's thread ----------------------- */
#define TRACK 8
static struct { const void *pcb; uint32_t nxt; } tracked[TRACK];
static volatile uint32_t tcp_samples, tcp_closed, tcp_wnd_min = UINT32_MAX, tcp_n;
static volatile uint64_t tcp_wnd_sum;

static void tcp_sample(void *arg)
{
    (void)arg;
    const struct tcp_pcb *best = NULL;
    uint32_t best_d = 0, n = 0;
    for (const struct tcp_pcb *p = tcp_active_pcbs; p; p = p->next) {
        if (p->state != ESTABLISHED) continue;
        n++;
        int slot = -1, free_slot = -1;
        for (int i = 0; i < TRACK; i++) {
            if (tracked[i].pcb == p) slot = i;
            else if (!tracked[i].pcb && free_slot < 0) free_slot = i;
        }
        uint32_t d = 0;
        if (slot >= 0) { d = p->rcv_nxt - tracked[slot].nxt; tracked[slot].nxt = p->rcv_nxt; }
        else if (free_slot >= 0) { tracked[free_slot].pcb = p; tracked[free_slot].nxt = p->rcv_nxt; }
        if (d > best_d) { best_d = d; best = p; }
    }
    /* forget closed ones */
    for (int i = 0; i < TRACK; i++) {
        bool alive = false;
        for (const struct tcp_pcb *p = tcp_active_pcbs; p; p = p->next) if (p == tracked[i].pcb) alive = true;
        if (!alive) tracked[i].pcb = NULL;
    }
    tcp_n = n;
    if (best && best_d > 0) {
        uint32_t w = best->rcv_wnd;
        tcp_samples++;
        tcp_wnd_sum += w;
        if (w < tcp_wnd_min) tcp_wnd_min = w;
        if (w < 8192) tcp_closed++;
    }
}

/* ---- the sampler ------------------------------------------------------- */
#define MAXT 64
#define NSTK 48
typedef struct { char name[16]; uint32_t kib, min_hwm, seen; } stk_t;
static stk_t stk[NSTK];
static unsigned nstk;
static volatile bool sample_on;
static TaskHandle_t sampler;
enum { G_RT, G_DEC, G_TOR, G_LOAD, G_IDLE, G_OTHER, G_SAMPLER, G_N };
static const char *gname[G_N] = {"rt", "dec", "tor", "load", "idle", "other", "sampler"};

static uint32_t stack_kib(TaskHandle_t h, StackType_t *base)
{
    TaskSnapshot_t s;
    if (vTaskGetSnapshot(h, &s) != pdTRUE || !s.pxEndOfStack || !base) return 0;
    return (uint32_t)(((uint8_t *)s.pxEndOfStack - (uint8_t *)base + 1023) / 1024);
}

static void stk_note(const char *name, uint32_t kib, uint32_t hwm)
{
    for (unsigned i = 0; i < nstk; i++) {
        if (stk[i].kib == kib && strncmp(stk[i].name, name, 15) == 0) {
            if (hwm < stk[i].min_hwm) stk[i].min_hwm = hwm;
            stk[i].seen++;
            return;
        }
    }
    if (nstk < NSTK) {
        strncpy(stk[nstk].name, name, 15);
        stk[nstk].kib = kib; stk[nstk].min_hwm = hwm; stk[nstk].seen = 1;
        nstk++;
    }
}

static void sampler_task(void *arg)
{
    (void)arg;
    static TaskStatus_t t[MAXT];
    static struct { UBaseType_t num; uint32_t rt; } prev[MAXT];
    static unsigned nprev;
    uint64_t acc[G_N] = {0};
    uint64_t acc_total = 0;
    unsigned ticks = 0, rt_prio_min = 99, rt_prio_max = 0;
    uint32_t frames0 = frames;
    int64_t w0 = esp_timer_get_time();
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(200));
        if (!sample_on) { nprev = 0; continue; }
        /* Only once lwIP runs: before it (the boot's hold) its mailbox does not exist. */
        if (xTaskGetHandle("tcpip")) (void)tcpip_callback(tcp_sample, NULL);
        unsigned n = uxTaskGetSystemState(t, MAXT, NULL);
        for (unsigned i = 0; i < n; i++) {
            uint32_t kib = stack_kib(t[i].xHandle, t[i].pxStackBase);
            const char *nm = t[i].pcTaskName;
            bool tor = strncmp(nm, "tor", 3) == 0;
            if (tor || strncmp(nm, "lv_", 3) == 0) stk_note(nm, kib, (uint32_t)t[i].usStackHighWaterMark);
            uint32_t d = 0;
            for (unsigned j = 0; j < nprev; j++) {
                if (prev[j].num == t[i].xTaskNumber) { d = t[i].ulRunTimeCounter - prev[j].rt; break; }
            }
            int g;
            if (t[i].xHandle == sampler) g = G_SAMPLER;
            else if (strncmp(nm, "tor-rt", 6) == 0 && kib >= 150) {
                g = G_RT;
                if (t[i].uxCurrentPriority < rt_prio_min) rt_prio_min = t[i].uxCurrentPriority;
                if (t[i].uxCurrentPriority > rt_prio_max) rt_prio_max = t[i].uxCurrentPriority;
            }
            else if (tor && kib == 32) g = G_DEC;
            else if (tor) g = G_TOR;
            else if (strncmp(nm, "lv_", 3) == 0) g = G_LOAD;
            else if (strncmp(nm, "IDLE", 4) == 0) g = G_IDLE;
            else g = G_OTHER;
            acc[g] += d;
            acc_total += d;
        }
        nprev = n < MAXT ? n : MAXT;
        for (unsigned i = 0; i < nprev; i++) { prev[i].num = t[i].xTaskNumber; prev[i].rt = t[i].ulRunTimeCounter; }
        if (++ticks < 10) continue;
        int64_t now = esp_timer_get_time();
        uint32_t ms = (uint32_t)((now - w0) / 1000);
        uint32_t fr = frames - frames0;
        printf("SG115 {\"event\":\"cpu\",\"ms\":%" PRId64 ",\"window_ms\":%u", now / 1000, (unsigned)ms);
        for (int g = 0; g < G_N; g++) {
            printf(",\"%s\":%u", gname[g], acc_total ? (unsigned)(acc[g] * 1000 / acc_total) : 0u);
        }
        uint32_t ts = tcp_samples;
        printf(",\"rt_prio\":[%u,%u],\"fps10\":%u,\"load_on\":%s,\"tcp_n\":%u,\"tcp_samples\":%u,\"wnd_min\":%u,\"wnd_avg\":%u,\"wnd_lt8k\":%u}\n",
               rt_prio_min == 99 ? 0u : rt_prio_min, rt_prio_max, ms ? (unsigned)(fr * 10000u / ms) : 0u, load_on ? "true" : "false",
               (unsigned)tcp_n, (unsigned)ts, ts ? (unsigned)tcp_wnd_min : 0u, ts ? (unsigned)(tcp_wnd_sum / ts) : 0u,
               (unsigned)tcp_closed);
        memset(acc, 0, sizeof acc);
        acc_total = 0; ticks = 0; rt_prio_min = 99; rt_prio_max = 0;
        frames0 = frames; w0 = now;
        tcp_samples = 0; tcp_closed = 0; tcp_wnd_min = UINT32_MAX; tcp_wnd_sum = 0;
    }
}

void lab115_cpusample(bool on)
{
    if (!sampler) xTaskCreate(sampler_task, "lab_sampler", 6144, NULL, 20, &sampler);
    sample_on = on;
    printf("SG115 {\"event\":\"cpusample\",\"on\":%s}\n", on ? "true" : "false");
}

void lab115_stacks(bool reset)
{
    for (unsigned i = 0; i < nstk; i++) {
        printf("SG115 {\"event\":\"stack\",\"name\":\"%.15s\",\"kib\":%u,\"min_free\":%u,\"used\":%u,\"seen\":%u}\n",
               stk[i].name, (unsigned)stk[i].kib, (unsigned)stk[i].min_hwm,
               (unsigned)(stk[i].kib * 1024u > stk[i].min_hwm ? stk[i].kib * 1024u - stk[i].min_hwm : 0u), (unsigned)stk[i].seen);
    }
    printf("SG115 {\"event\":\"stacks_end\",\"n\":%u,\"reset\":%s}\n", nstk, reset ? "true" : "false");
    if (reset) nstk = 0;
}

void lab115_torprio(const char *arg)
{
    unsigned rt = 255, dec = 255, fixed = 0;
    if (sscanf(arg, "%u %u %u", &rt, &dec, &fixed) != 3 || rt > 255 || dec > 255 || fixed > 1) {
        puts("SG115 {\"event\":\"torprio_refused\"}");
        return;
    }
    sgtor_lab_prio(rt == 255 ? UINT32_MAX : rt, dec == 255 ? UINT32_MAX : dec, fixed);
    /* Tor threads that run already: the runtime's workers now (255: left as they are). */
    unsigned changed = 0;
    if (rt != 255) {
        static TaskStatus_t t[MAXT];
        unsigned n = uxTaskGetSystemState(t, MAXT, NULL);
        for (unsigned i = 0; i < n; i++) {
            if (strncmp(t[i].pcTaskName, "tor-rt", 6) == 0 && stack_kib(t[i].xHandle, t[i].pxStackBase) >= 150) {
                vTaskPrioritySet(t[i].xHandle, rt);
                changed++;
            }
        }
    }
    printf("SG115 {\"event\":\"torprio\",\"rt\":%u,\"dec\":%u,\"fixed_timeout\":%u,\"running_changed\":%u}\n", rt, dec, fixed, changed);
}
