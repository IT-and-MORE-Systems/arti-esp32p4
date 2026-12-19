/* #112 (LAB ONLY): the Phone's fragmented PSRAM on the desk board, a console
 * whose stderr fails, and how long each core's idle task was kept from running.
 * None of this is in the Tor archive or the component. */
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>
#include "esp_freertos_hooks.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_vfs.h"
#include "esp_vfs_ops.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

/* #130: the device's PSRAM heap only (it has MALLOC_CAP_DEFAULT, Tor's region has not): never Tor's region. */
#define PS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT | MALLOC_CAP_DEFAULT)

/* ---- the Phone-like heap ---------------------------------------------------
 * All free PSRAM is taken in holes of `hole` bytes, each followed by a small
 * pinned block; what is left is pinned whole. Then exactly enough holes are
 * freed for `target` bytes: free PSRAM is then about `target`, in pieces no
 * larger than one hole (the pins keep them apart). The same steps give the same
 * layout on every boot. */
static void *holes[96];
static void *held[96 + 96 + 512];
static unsigned nheld;
void lab_phone_heap(size_t target, size_t max_block)
{
    size_t before = heap_caps_get_free_size(PS), largest_before = heap_caps_get_largest_free_block(PS);
    unsigned holes_wanted = (unsigned)((target + max_block - 1) / max_block);
    size_t hole = (target / holes_wanted) & ~(size_t)63;
    unsigned n = 0, tails = 0;
    while (n < 96) {
        void *h = heap_caps_malloc(hole, PS);
        if (!h) break;
        void *pin = heap_caps_malloc(256, PS);
        if (!pin) { heap_caps_free(h); break; }
        held[nheld++] = pin;
        holes[n++] = h;
    }
    size_t l;
    while (tails < 512 && (l = heap_caps_get_largest_free_block(PS)) >= 1024) {
        void *t = heap_caps_malloc(l, PS);
        if (!t) break;
        held[nheld++] = t;
        tails++;
    }
    unsigned freed = 0;
    for (unsigned i = 0; i < n; i++) {
        if (freed < holes_wanted) { heap_caps_free(holes[i]); freed++; }
        else held[nheld++] = holes[i];
    }
    printf("SG112 {\"event\":\"phone_heap\",\"target\":%u,\"hole\":%u,\"holes\":%u,\"freed\":%u,\"tails\":%u,"
           "\"psram_free_before\":%u,\"largest_before\":%u,\"psram_free_after\":%u,\"largest_after\":%u}\n",
           (unsigned)target, (unsigned)hole, n, freed, tails, (unsigned)before, (unsigned)largest_before,
           (unsigned)heap_caps_get_free_size(PS), (unsigned)heap_caps_get_largest_free_block(PS));
}

/* Give the pinned PSRAM back (the device's memory is whole again). */
void lab_phone_heap_release(void)
{
    unsigned n = nheld;
    for (unsigned i = 0; i < nheld; i++) heap_caps_free(held[i]);
    nheld = 0;
    printf("SG112 {\"event\":\"phone_heap_released\",\"blocks\":%u,\"psram_free\":%u,\"largest\":%u}\n", n,
           (unsigned)heap_caps_get_free_size(PS), (unsigned)heap_caps_get_largest_free_block(PS));
}

/* ---- a stderr that fails ---------------------------------------------------
 * A file system whose writes fail with EIO, as the Phone's USB console does
 * without a host; fd 2 is closed and reopened on it (the lowest free number). */
static ssize_t fail_write(void *ctx, int fd, const void *data, size_t size)
{
    (void)ctx; (void)fd; (void)data; (void)size;
    errno = EIO;
    return -1;
}
static int fail_open(void *ctx, const char *path, int flags, int mode) { (void)ctx; (void)path; (void)flags; (void)mode; return 0; }
static int fail_close(void *ctx, int fd) { (void)ctx; (void)fd; return 0; }
static const esp_vfs_fs_ops_t fail_ops = { .write_p = fail_write, .open_p = fail_open, .close_p = fail_close };

/* Returns the new descriptor (2 if it worked). */
int lab_stderr_fail(void)
{
    static bool registered;
    if (!registered && esp_vfs_register_fs("/sgfail", &fail_ops, ESP_VFS_FLAG_CONTEXT_PTR | ESP_VFS_FLAG_STATIC, NULL) != ESP_OK) return -1;
    registered = true;
    fflush(stderr);
    close(STDERR_FILENO);
    int fd = open("/sgfail/stderr", O_WRONLY);
    errno = 0;
    ssize_t w = write(STDERR_FILENO, "x", 1);
    printf("SG112 {\"event\":\"stderr_failing\",\"fd\":%d,\"write\":%d,\"errno\":%d}\n", fd, (int)w, errno);
    return fd;
}

/* ---- idle gaps -------------------------------------------------------------
 * Each core's idle task stamps the time it runs; a watcher at a high priority
 * keeps the longest time a core's idle task did not run (a thread that holds
 * a core without yielding keeps it out; the task watchdog fires at 5 s). */
static _Atomic int64_t idle_at[2], gap_max[2];
/* Idle gaps of at least 300 ms: core, end (ms since boot), length (ms). */
#define GAPS 32
static int64_t gaps[GAPS][3];
static char gap_who[GAPS][2][16];
static uint16_t gap_who_n[GAPS][2];
static atomic_uint ngaps;
static int64_t open_gap[2];
/* While a core's idle task is kept out: which task runs there, sampled every
 * 20 ms (up to 6 names per open gap, with their sample counts). */
#define WHO 6
static char who[2][WHO][16];
static uint16_t who_n[2][WHO];
static void who_note(int c)
{
    TaskHandle_t t = xTaskGetCurrentTaskHandleForCore(c);
    const char *name = t ? pcTaskGetName(t) : "?";
    if (strncmp(name, "idlegap", 7) == 0) return;   /* a watcher */
    for (int i = 0; i < WHO; i++) {
        if (who_n[c][i] && strncmp(who[c][i], name, 15) == 0) { who_n[c][i]++; return; }
        if (!who_n[c][i]) { strlcpy(who[c][i], name, 16); who_n[c][i] = 1; return; }
    }
}
static void who_close(int c, unsigned slot)
{
    /* The two names sampled most often in this gap. */
    for (int k = 0; k < 2; k++) {
        int best = -1;
        for (int i = 0; i < WHO; i++) if (who_n[c][i] && (best < 0 || who_n[c][i] > who_n[c][best])) best = i;
        if (best < 0) { gap_who[slot][k][0] = 0; gap_who_n[slot][k] = 0; continue; }
        if (slot < GAPS) { strlcpy(gap_who[slot][k], who[c][best], 16); gap_who_n[slot][k] = who_n[c][best]; }
        who_n[c][best] = 0;
    }
}
static bool idle_hook0(void) { atomic_store(&idle_at[0], esp_timer_get_time()); return true; }
static bool idle_hook1(void) { atomic_store(&idle_at[1], esp_timer_get_time()); return true; }
/* One watcher per core, pinned to the other core, so that the task it
 * samples is never itself (arg: the core it watches). */
static void gap_task(void *arg)
{
    int c = (int)(intptr_t)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(20));
        int64_t now = esp_timer_get_time();
        {
            int64_t g = now - atomic_load(&idle_at[c]);
            if (g > atomic_load(&gap_max[c])) atomic_store(&gap_max[c], g);
            /* A gap ends when the idle task ran again: keep it if long. */
            if (g < 20000 && open_gap[c] >= 300000) {
                unsigned slot = atomic_fetch_add(&ngaps, 1);
                if (slot < GAPS) { gaps[slot][0] = c; gaps[slot][1] = now / 1000; gaps[slot][2] = open_gap[c] / 1000; who_close(c, slot); }
            }
            if (g < 20000) memset(who_n[c], 0, sizeof(who_n[c]));
            else who_note(c);
            open_gap[c] = g;
        }
    }
}
void lab_idle_gaps_start(void)
{
    int64_t now = esp_timer_get_time();
    atomic_store(&idle_at[0], now);
    atomic_store(&idle_at[1], now);
    esp_register_freertos_idle_hook_for_cpu(idle_hook0, 0);
    esp_register_freertos_idle_hook_for_cpu(idle_hook1, 1);
    xTaskCreatePinnedToCore(gap_task, "idlegap0", 3072, (void *)(intptr_t)0, 22, NULL, 1);
    xTaskCreatePinnedToCore(gap_task, "idlegap1", 3072, (void *)(intptr_t)1, 22, NULL, 0);
}
extern size_t sgtor_lab_yield(uint32_t *out, size_t n);
/* One row: the longest idle gap per core since the last row (and since boot),
 * and the Tor side's longest stretch between two yields. */
void lab_idle_gaps_row(const char *tag)
{
    static int64_t boot_max[2];
    int64_t g0 = atomic_exchange(&gap_max[0], 0), g1 = atomic_exchange(&gap_max[1], 0);
    if (g0 > boot_max[0]) boot_max[0] = g0;
    if (g1 > boot_max[1]) boot_max[1] = g1;
    uint32_t y[3] = {0, 0, 0};
    sgtor_lab_yield(y, 3);
    printf("SG112 {\"event\":\"yield\",\"tag\":\"%s\",\"s\":%" PRId64 ",\"idle_gap_ms\":[%" PRId64 ",%" PRId64 "],"
           "\"idle_gap_boot_ms\":[%" PRId64 ",%" PRId64 "],\"tor_longest_stretch_ms\":%" PRIu32 ",\"tor_yields\":%" PRIu32 ",\"cpu_time\":%s}\n",
           tag, esp_timer_get_time() / 1000000, g0 / 1000, g1 / 1000, boot_max[0] / 1000, boot_max[1] / 1000, y[0], y[1], y[2] ? "true" : "false");
    /* The long gaps since boot: [core, end ms, length ms]. */
    unsigned n = atomic_load(&ngaps);
    printf("SG112 {\"event\":\"idle_gaps\",\"tag\":\"%s\",\"count\":%u,\"gaps\":[", tag, n);
    for (unsigned i = 0; i < n && i < GAPS; i++)
        printf("%s[%d,%" PRId64 ",%" PRId64 ",\"%s\",%u,\"%s\",%u]", i ? "," : "", (int)gaps[i][0], gaps[i][1], gaps[i][2],
               gap_who[i][0], gap_who_n[i][0], gap_who[i][1], gap_who_n[i][1]);
    printf("]}\n");
}
