/* lab167.c - #167 lab: a stop at a chosen moment, with network changes around it.
 *
 * Console "torstopcase P MS NET RESTART" (runs on the Tor job worker):
 *   P        s: MS counts from the start of phase dir_stored; n: from now
 *   NET      0: no network change; 1: one change during the stop, one after it,
 *            and changes without a pause while the wipe runs; the last is `up`
 *   RESTART  1: simplego_tor_start() after the wipe
 * The stop is the Phone's (sgtor_start_cancel, 10 s limit). The changes are calls
 * of the public simplego_tor_network_changed(), as the device's network layer
 * makes them; no cable and no driver is touched.
 * One row per case: SG167 {"event":"stop_case",...}, after SG156 and SG131 rows.
 */
#include <inttypes.h>
#include <stdatomic.h>
#include <stdbool.h>
#include <stdio.h>
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "simplego_tor.h"
#include "simplego_tor_start.h"
#include "simplego_tor_status.h"

extern int lab_region_wipe(const char *tag);
extern void lab_arena_row(const char *tag);
extern void tor_stopped_poll(int64_t t, int64_t stopped, const char *after);

static atomic_int s_net;          /* 0 idle, 1 change without a pause, 2 end */
static atomic_uint s_changes;
static atomic_bool s_net_done;
static void net_task(void *arg)
{
    (void)arg;
    bool up = false;
    while (atomic_load(&s_net) != 2) {
        if (atomic_load(&s_net) != 1) { vTaskDelay(1); continue; }
        simplego_tor_network_changed(up);
        up = !up;
        if ((atomic_fetch_add(&s_changes, 1) & 63) == 63) vTaskDelay(1);
    }
    atomic_store(&s_net_done, true);
    vTaskDelete(NULL);
}
static void once_task(void *arg)
{
    (void)arg;
    vTaskDelay(pdMS_TO_TICKS(30));   /* while the stop runs */
    simplego_tor_network_changed(false);
    vTaskDelete(NULL);
}

void lab167_stop_case(char phase, uint32_t ms, bool net, bool restart)
{
    int64_t t0 = esp_timer_get_time(), from = t0;
    bool seen = phase != 's';
    sg_tor_status_public_t s;
    while (!seen && esp_timer_get_time() - t0 < 180000000) {
        simplego_tor_status_public(&s);
        if (s.phase == SG_TOR_PHASE_DIR_STORED) { seen = true; from = esp_timer_get_time(); break; }
        vTaskDelay(pdMS_TO_TICKS(10));
    }
    while (esp_timer_get_time() - from < (int64_t)ms * 1000) vTaskDelay(1);
    simplego_tor_status_public(&s);
    const char *at = simplego_tor_phase_name((sg_tor_phase_t)s.phase);
    if (net) xTaskCreate(once_task, "sg167once", 4096, NULL, 4, NULL);
    int64_t t1 = esp_timer_get_time();
    int rc = sgtor_start_cancel(10000);
    int64_t t2 = esp_timer_get_time();
    tor_stopped_poll(t1, t2, "case167");
    int64_t t3 = esp_timer_get_time();
    unsigned during = 0;
    if (net) {
        simplego_tor_network_changed(true);
        atomic_store(&s_changes, 0);
        atomic_store(&s_net_done, false);
        atomic_store(&s_net, 1);
        if (xTaskCreatePinnedToCore(net_task, "sg167net", 4096, NULL, 6, NULL, xPortGetCoreID() ^ 1) != pdPASS) atomic_store(&s_net_done, true);
        while (atomic_load(&s_changes) < 8 && !atomic_load(&s_net_done)) vTaskDelay(1);
        during = atomic_load(&s_changes);
    }
    int wipe = lab_region_wipe("case167");
    if (net) {
        during = atomic_load(&s_changes) - during;
        atomic_store(&s_net, 2);
        while (!atomic_load(&s_net_done)) vTaskDelay(1);
        atomic_store(&s_net, 0);
        simplego_tor_network_changed(true);
    }
    printf("SG167 {\"event\":\"stop_case\",\"phase\":\"%s\",\"asked_ms\":%u,\"in_phase\":%s,\"stop_rc\":%d,\"stop_ms\":%" PRId64
           ",\"stopped_ms\":%" PRId64 ",\"net\":%d,\"changes_beside_wipe\":%u,\"wipe_rc\":%d,\"ms\":%" PRId64 "}\n", at, (unsigned)ms,
           seen ? "true" : "false", rc, (t2 - t1) / 1000, (t3 - t1) / 1000, net, during, wipe, t1 / 1000);
    lab_arena_row("case167");
    if (restart) printf("SG167 {\"event\":\"case_restart\",\"rc\":%d}\n", simplego_tor_start());
}
