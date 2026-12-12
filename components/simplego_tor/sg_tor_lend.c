/**
 * sg_tor_lend.c - the block a device lends for Tor's start (#105)
 *
 * simplego_tor_start.h describes the contract. Tor's Rust side places start
 * buffers in the block (alloc::lent) and calls sgtor_lend_give_back() when
 * the start is over; this file takes the block from the device, answers the
 * device's reclaim, and returns the block from its own task once nothing is
 * left in it. The block is never returned while Tor has a byte in it.
 *
 * Copyright (C) 2026 Sascha Dämgen, IT & MORE Systems
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdatomic.h>
#include <stdio.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "simplego_tor_start.h"

/* rust/board_smp.rs */
extern bool sgtor_lend_attach(void *base, size_t size);
extern void sgtor_lend_close(void);
extern size_t sgtor_lend_live(void);
extern bool sgtor_lend_detach(void);
extern void sgtor_lend_row(const char *tag, int64_t ms);
extern int sgtor_start_cancel(uint32_t timeout_ms);

/* The device's deadline for a reclaim (sg_mem_reclaim waits 3 s). */
#define RECLAIM_DEADLINE_MS 3000
/* The start is cancelled within this; the rest of the deadline is the wait for
 * the block to empty. */
#define CANCEL_MS 2400

enum { JOB_GIVE_BACK = 1, JOB_RECLAIM = 2 };

static const simplego_tor_lender_t *s_lender;
static atomic_bool s_lent;         /* the block is ours (attached) */
static atomic_bool s_returning;    /* a job will return it */
static QueueHandle_t s_jobs;
static int64_t s_job_us;           /* when the job was asked (worker only after the post) */
static simplego_tor_lend_stats_t s_stats;
static portMUX_TYPE s_mux = portMUX_INITIALIZER_UNLOCKED;

static int64_t now_ms(void) { return esp_timer_get_time() / 1000; }

static void post(uint8_t job)
{
    if (s_jobs) xQueueSend(s_jobs, &job, 0);
}

static void on_reclaim(void *ctx)
{
    (void)ctx;
    if (!atomic_load(&s_lent)) return;
    portENTER_CRITICAL(&s_mux);
    s_stats.reclaims++;
    portEXIT_CRITICAL(&s_mux);
    /* No new buffers from now on; the worker cancels the start. */
    sgtor_lend_close();
    s_job_us = esp_timer_get_time();
    atomic_store(&s_returning, true);
    post(JOB_RECLAIM);
}

/* Return the block once it is empty. True when it went back. */
static bool give_back_when_empty(const char *why, int64_t since_us, int64_t deadline_us)
{
    for (;;) {
        if (sgtor_lend_live() == 0 && sgtor_lend_detach()) {
            int64_t zero_us = s_lender && s_lender->lend_return ? s_lender->lend_return() : 0;
            uint32_t ms = (uint32_t)((esp_timer_get_time() - since_us) / 1000);
            portENTER_CRITICAL(&s_mux);
            s_stats.returns++;
            s_stats.last_return_ms = ms;
            if (deadline_us && esp_timer_get_time() > deadline_us) s_stats.returns_late++;
            portEXIT_CRITICAL(&s_mux);
            atomic_store(&s_lent, false);
            atomic_store(&s_returning, false);
            printf("SG105 {\"event\":\"lend_returned\",\"why\":\"%s\",\"ms\":%lld,\"after_ms\":%lu,\"zero_us\":%lld}\n", why,
                   (long long)now_ms(), (unsigned long)ms, (long long)zero_us);
            return true;
        }
        /* Not empty yet: a buffer of the start is still being freed. */
        int64_t t = esp_timer_get_time();
        if (deadline_us && t > deadline_us && t - deadline_us < 25000)
            printf("SG105 {\"event\":\"lend_late\",\"why\":\"%s\",\"live\":%u}\n", why, (unsigned)sgtor_lend_live());
        vTaskDelay(pdMS_TO_TICKS(20));
    }
}

static void lend_task(void *arg)
{
    (void)arg;
    for (;;) {
        uint8_t job;
        if (xQueueReceive(s_jobs, &job, portMAX_DELAY) != pdTRUE) continue;
        if (!atomic_load(&s_lent)) continue;
        int64_t since = s_job_us;
        if (job == JOB_RECLAIM) {
            int rc = sgtor_start_cancel(CANCEL_MS);
            printf("SG105 {\"event\":\"start_cancelled\",\"rc\":%d,\"ms\":%lld,\"cancel_ms\":%lld,\"live\":%u}\n", rc,
                   (long long)now_ms(), (long long)((esp_timer_get_time() - since) / 1000), (unsigned)sgtor_lend_live());
            give_back_when_empty("reclaim", since, since + RECLAIM_DEADLINE_MS * 1000LL);
        } else {
            sgtor_lend_row("give_back", now_ms());
            give_back_when_empty("start_over", since, 0);
        }
    }
}

void simplego_tor_set_lender(const simplego_tor_lender_t *lender)
{
    s_lender = lender;
    if (lender && !s_jobs) {
        s_jobs = xQueueCreate(4, 1);
        /* Rust runs on this task (the cancel): a PSRAM stack as the device's
         * other Rust tasks. It never touches the flash. */
        if (!s_jobs || xTaskCreatePinnedToCoreWithCaps(lend_task, "sgtorlend", 24 * 1024, NULL, 4, NULL, tskNO_AFFINITY,
                                                       MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS)
            printf("SG105 {\"event\":\"lend_task_failed\"}\n");
    }
}

/* simplego_tor_start (sg_transport_tor.c): take the block for this start. */
void sgtor_lend_take(void)
{
    if (!s_lender || !s_lender->lend || atomic_load(&s_lent) || atomic_load(&s_returning)) return;
    size_t size = 0;
    void *base = s_lender->lend(&size, on_reclaim, NULL);
    if (!base) {
        printf("SG105 {\"event\":\"lend\",\"got\":false,\"ms\":%lld}\n", (long long)now_ms());
        return;
    }
    if (!sgtor_lend_attach(base, size)) {
        if (s_lender->lend_return) s_lender->lend_return();
        printf("SG105 {\"event\":\"lend\",\"got\":false,\"refused\":true,\"ms\":%lld}\n", (long long)now_ms());
        return;
    }
    atomic_store(&s_lent, true);
    portENTER_CRITICAL(&s_mux);
    s_stats.lends++;
    portEXIT_CRITICAL(&s_mux);
    printf("SG105 {\"event\":\"lend\",\"got\":true,\"size\":%u,\"ms\":%lld}\n", (unsigned)size, (long long)now_ms());
}

/* rust/board_smp.rs: the start is over (ready, or ended before). */
void sgtor_lend_give_back(void)
{
    if (!atomic_load(&s_lent) || atomic_exchange(&s_returning, true)) return;
    sgtor_lend_close();
    s_job_us = esp_timer_get_time();
    post(JOB_GIVE_BACK);
}

extern size_t sgtor_lend_peak(void);
extern size_t sgtor_lend_placed(void);
void simplego_tor_lend_stats(simplego_tor_lend_stats_t *out)
{
    if (!out) return;
    portENTER_CRITICAL(&s_mux);
    *out = s_stats;
    portEXIT_CRITICAL(&s_mux);
    out->peak_bytes = (uint32_t)sgtor_lend_peak();
    out->placed_bytes = (uint32_t)sgtor_lend_placed();
}
