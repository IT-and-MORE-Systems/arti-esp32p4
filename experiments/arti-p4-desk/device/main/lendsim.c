/* #105 (LAB ONLY): the Phone's block lending, simulated on the desk board.
 *
 * As SimpleGo Phone 19d's sg_mem_lend: one block of 9,437,184 bytes in PSRAM,
 * reserved at boot; lent to one borrower; on return all of it is zeroed, then
 * it is free; a reclaim calls the borrower's callback on the asking task and
 * waits up to 3 s for the return. "lendreclaim" asks for it back now;
 * "torreclaimat MS" restarts the board and asks for it MS after boot, then
 * lends it again 5 s after it came back (simplego_tor_start, as the Phone
 * would after the calculation check). Rows: SG105. */
#include <stdatomic.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "simplego_tor.h"
#include "simplego_tor_start.h"

#define BLOCK_BYTES 9437184u

static uint8_t *s_block;
static atomic_bool s_lent, s_held;
static simplego_tor_reclaim_cb_t s_cb;
static void *s_ctx;
static int64_t s_lent_us;
/* r105c: the desk frees the block after the second return (the re-lent start
 * reached ready): a block kept for good made the warm start abort after ready
 * (t105w2: a 1.9 MB allocation failed, PSRAM short). The Phone keeps it. */
static unsigned s_returns;

static void *sim_lend(size_t *size, simplego_tor_reclaim_cb_t reclaim, void *ctx)
{
    if (!s_block || atomic_load(&s_held) || atomic_exchange(&s_lent, true)) return NULL;
    s_cb = reclaim;
    s_ctx = ctx;
    s_lent_us = esp_timer_get_time();
    if (size) *size = BLOCK_BYTES;
    return s_block;
}

static int64_t sim_return(void)
{
    if (!atomic_load(&s_lent)) return 0;
    int64_t t = esp_timer_get_time();
    memset(s_block, 0, BLOCK_BYTES);
    int64_t us = esp_timer_get_time() - t;
    printf("SG105 {\"event\":\"sim_returned\",\"ms\":%lld,\"lent_ms\":%lld,\"zero_us\":%lld}\n",
           (long long)(esp_timer_get_time() / 1000), (long long)((t - s_lent_us) / 1000), (long long)us);
    s_cb = NULL;
    atomic_store(&s_lent, false);
    if (++s_returns == 2) {
        heap_caps_free(s_block);
        s_block = NULL;
        printf("SG105 {\"event\":\"sim_block_freed\",\"ms\":%lld}\n", (long long)(esp_timer_get_time() / 1000));
    }
    return us;
}

static const simplego_tor_lender_t s_sim = {.lend = sim_lend, .lend_return = sim_return};

/* Boot: reserve the block and lend it to Tor. False if PSRAM had no room. */
bool lendsim_init(void)
{
    s_block = heap_caps_malloc(BLOCK_BYTES, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT);
    printf("SG105 {\"event\":\"sim_block\",\"ok\":%s,\"bytes\":%u}\n", s_block ? "true" : "false", BLOCK_BYTES);
    if (s_block) simplego_tor_set_lender(&s_sim);
    return s_block != NULL;
}

/* As sg_mem_reclaim: the callback on this task, then up to wait_ms for the
 * return. True: back. */
bool lendsim_reclaim(uint32_t wait_ms)
{
    if (!atomic_load(&s_lent)) {
        printf("SG105 {\"event\":\"sim_reclaim\",\"lent\":false}\n");
        return true;
    }
    int64_t t = esp_timer_get_time();
    atomic_store(&s_held, true);
    if (s_cb) s_cb(s_ctx);
    while (atomic_load(&s_lent) && esp_timer_get_time() - t < (int64_t)wait_ms * 1000) vTaskDelay(pdMS_TO_TICKS(5));
    bool back = !atomic_load(&s_lent);
    printf("SG105 {\"event\":\"sim_reclaim\",\"lent\":true,\"back\":%s,\"ms\":%lld,\"waited_ms\":%lld}\n",
           back ? "true" : "false", (long long)(t / 1000), (long long)((esp_timer_get_time() - t) / 1000));
    return back;
}

/* The block is idle again: the next lend may take it. */
void lendsim_release_hold(void) { atomic_store(&s_held, false); }

/* "torreclaimat": ask for the block at at_ms after boot, give it back to the
 * Phone's own use for 5 s, then let Tor start again. */
static void reclaim_task(void *arg)
{
    uint32_t at_ms = (uint32_t)(uintptr_t)arg;
    while (esp_timer_get_time() / 1000 < at_ms) vTaskDelay(pdMS_TO_TICKS(10));
    bool back = lendsim_reclaim(3000);
    /* Wait for the return even if it is late (the row above says so). */
    while (atomic_load(&s_lent)) vTaskDelay(pdMS_TO_TICKS(10));
    vTaskDelay(pdMS_TO_TICKS(5000));
    lendsim_release_hold();
    int rc = simplego_tor_start();
    printf("SG105 {\"event\":\"sim_restart\",\"rc\":%d,\"back_in_time\":%s,\"ms\":%lld}\n", rc, back ? "true" : "false",
           (long long)(esp_timer_get_time() / 1000));
    vTaskDelete(NULL);
}

void lendsim_reclaim_at(uint32_t at_ms)
{
    xTaskCreate(reclaim_task, "lendsim", 4096, (void *)(uintptr_t)at_ms, 5, NULL);
}
