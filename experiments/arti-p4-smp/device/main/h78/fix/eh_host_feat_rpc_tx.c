/*
 * SPDX-FileCopyrightText: 2026 Espressif Systems (Shanghai) CO LTD
 *
 * SPDX-License-Identifier: Apache-2.0
 */
/* TX queue + worker thread. */

#include <inttypes.h>
#include <stdbool.h>
#include <stdatomic.h>
#include <string.h>

#include "eh_host_feat_rpc_priv.h"

typedef struct {
    int32_t  msg_id;
    void    *app_req;
    uint8_t *wire;
    size_t wire_len;
    uint32_t uid;
} tx_item_t;

static eh_host_port_queue_t  *g_tx_q;
static eh_host_port_task_t   *g_tx_thread;
static bool              g_tx_thread_running;
static atomic_bool g_tx_stop_requested;
/* Stable across stop/reinit so an overlapping admission can be rejected. */
static eh_host_port_mutex_t *g_tx_gate;
static eh_host_port_sem_t *g_tx_exited;
static uint32_t g_start_uid;

static void tx_worker(void *arg);

int eh_rpc_tx_init(uint32_t depth)
{
    uint32_t cap = depth ? depth : EH_RPC_DEFAULT_QUEUE_DEPTH;
    if (!g_tx_gate) g_tx_gate = eh_host_port_mutex_create();
    if (!g_tx_gate || g_tx_q) return -1;
    g_tx_stop_requested = true;
    g_tx_q = eh_host_port_queue_create(cap, sizeof(tx_item_t));
    return g_tx_q ? 0 : -1;
}

void eh_rpc_tx_deinit(void)
{
    if (!g_tx_gate) return;
    eh_host_port_mutex_lock(g_tx_gate);
    if (g_tx_q) {
        eh_host_port_queue_destroy(g_tx_q);
        g_tx_q = NULL;
    }
    eh_host_port_mutex_unlock(g_tx_gate);
}

int eh_rpc_tx_start(void)
{
    if (g_tx_thread_running) {
        return g_tx_stop_requested ? -1 : 0;
    }
    g_start_uid = eh_rpc_uid_alloc(); /* Older admissions cannot cross restart. */
    if (!g_start_uid) return -1;
    g_tx_exited = eh_host_port_sem_create();
    if (!g_tx_exited) return -1;
    g_tx_stop_requested = false;
    eh_host_port_task_create_cfg_t tcfg = {
        .fn = tx_worker, .arg = NULL,
        .stack_bytes = 0, .priority = 0, .name = "eh_rpc_tx",
    };
    if (eh_host_port_task_create(&tcfg, &g_tx_thread) != EH_HOST_PORT_OK) {
        g_tx_stop_requested = true;
        eh_host_port_sem_destroy(g_tx_exited);
        g_tx_exited = NULL;
        ESP_LOGD("eh_host_feat_rpc", "tx_start: task_create failed");
        return -1;
    }
    g_tx_thread_running = true;
    return 0;
}

int eh_rpc_tx_stop(void)
{
    if (!g_tx_thread_running) {
        return 0;
    }
    eh_host_port_mutex_lock(g_tx_gate);
    g_tx_stop_requested = true;
    eh_host_port_mutex_unlock(g_tx_gate);
    tx_item_t scratch;
    while (eh_host_port_queue_receive(g_tx_q, &scratch, 0) == EH_HOST_PORT_OK) {
        if (scratch.app_req) eh_rpc_ctx()->proto_ops->free_ctrl_cmd(scratch.app_req);
        free(scratch.wire);
        if (scratch.uid) {
            eh_rpc_sync_post(scratch.uid, NULL);
            eh_rpc_async_dispatch_fail(scratch.uid, EH_RPC_STATUS_TRANSPORT);
        }
    }
    tx_item_t wake = { 0 };
    (void)eh_host_port_queue_send(g_tx_q, &wake, 0);
    if (eh_host_port_sem_wait_ms(g_tx_exited, EH_RPC_TEARDOWN_TIMEOUT_MS) != EH_HOST_PORT_OK)
        return -1; /* Worker still owns its item and engine. Retry cleanup later. */
    eh_host_port_task_join(g_tx_thread);
    eh_host_port_task_destroy(g_tx_thread);
    eh_host_port_sem_destroy(g_tx_exited);
    g_tx_exited = NULL;
    g_tx_thread = NULL;
    g_tx_thread_running = false;
    return 0;
}

static int enqueue_item(const tx_item_t *item)
{
    if (!g_tx_gate) return -1;
    eh_host_port_mutex_lock(g_tx_gate);
    int rc = -1;
    if (!g_tx_stop_requested && eh_rpc_is_ready() && item->uid > g_start_uid && g_tx_q &&
        eh_host_port_queue_send(g_tx_q, item, 0) == EH_HOST_PORT_OK) rc = 0;
    eh_host_port_mutex_unlock(g_tx_gate);
    return rc;
}

int eh_rpc_tx_enqueue_borrowed(uint32_t uid, int32_t msg_id, void *app_req,
                               const eh_host_rpc_proto_ops_t *proto)
{
    if (!uid) return -1;
    eh_host_rpc_tx_ctx_t ctx = { .uid = uid, .msg_id = msg_id, .app_req = app_req };
    tx_item_t item = { .uid = uid, .msg_id = msg_id };
    if (proto->pack_req_payload(&ctx, &item.wire, &item.wire_len) != 0 ||
        !item.wire || !item.wire_len || enqueue_item(&item) != 0) {
        free(item.wire);
        return -1;
    }
    return 0;
}

uint32_t eh_rpc_tx_begin(const eh_host_rpc_proto_ops_t **proto, uint32_t *timeout_ms)
{
    uint32_t uid = 0;
    if (!g_tx_gate) return 0;
    eh_host_port_mutex_lock(g_tx_gate);
    if (!g_tx_stop_requested && eh_rpc_is_ready()) {
        uid = eh_rpc_uid_alloc();
        *proto = eh_rpc_ctx()->proto_ops;
        *timeout_ms = eh_rpc_ctx()->rpc_timeout_ms;
    }
    eh_host_port_mutex_unlock(g_tx_gate);
    return uid;
}

int eh_rpc_tx_enqueue_uid(uint32_t uid, int32_t msg_id, void *app_req)
{
    tx_item_t item = { .uid = uid, .msg_id = msg_id, .app_req = app_req };
    return enqueue_item(&item);
}

static void tx_worker(void *arg)
{
    (void)arg;

    while (!g_tx_stop_requested) {
        if (!eh_rpc_is_ready()) {
            eh_host_port_task_delay_ms(10);
            continue;
        }

        tx_item_t item;
        eh_host_port_err_t r = eh_host_port_queue_receive(g_tx_q, &item, EH_HOST_PORT_WAIT_FOREVER);
        /* NULL app_req is the stop wake-up; senders never queue one */
        if (r != EH_HOST_PORT_OK || (!item.app_req && !item.wire)) {
            continue;
        }

        eh_rpc_ctx_t *ctx = eh_rpc_ctx();
        uint32_t uid = item.uid;

        eh_host_rpc_tx_ctx_t tx_ctx = {
            .uid     = uid,
            .msg_id  = item.msg_id,
            .app_req = item.app_req,
        };

        uint8_t *buf = item.wire;
        size_t len = item.wire_len;
        if (item.app_req) {
            /* The queue/worker is the sole owner until serialization ends.
             * A timeout retires only the response slot. */
            int rc = ctx->proto_ops->pack_req_payload(&tx_ctx, &buf, &len);
            ctx->proto_ops->free_ctrl_cmd(item.app_req);
            if (rc != 0 || !buf || !len || g_tx_stop_requested) {
                free(buf);
                eh_rpc_sync_post(uid, NULL);
                eh_rpc_async_dispatch_fail(uid, EH_RPC_STATUS_TRANSPORT);
                continue;
            }
        }
        if (g_tx_stop_requested) {
            free(buf);
            eh_rpc_sync_post(uid, NULL);
            eh_rpc_async_dispatch_fail(uid, EH_RPC_STATUS_TRANSPORT);
            continue;
        }
        int tx_rc = 0;
        uint16_t max_payload_len = ctx->io_ops->max_payload_len;
        if (ctx->io_ops->tx_bytes_chunked && !max_payload_len) {
            max_payload_len = EH_HOST_RPC_SERIAL_MAX_PAYLOAD_BYTES;
        }
        if (ctx->io_ops->tx_bytes_chunked && max_payload_len &&
            len > max_payload_len) {
            tx_rc = ctx->io_ops->tx_bytes_chunked(buf, len, max_payload_len,
                                                  ctx->io_ops->ctx);
        } else {
            tx_rc = ctx->io_ops->tx_bytes(buf, len, ctx->io_ops->ctx);
        }
        free(buf);

        if (tx_rc < 0) {
            ESP_LOGW("eh_host_feat_rpc", "tx_worker: io_ops.tx_bytes failed (rc=%d msg_id=%" PRId32 ")", tx_rc, item.msg_id);
            eh_rpc_sync_post(uid, NULL);
            eh_rpc_async_dispatch_fail(uid, EH_RPC_STATUS_TRANSPORT);
            continue;
        }
    }
    eh_host_port_sem_post(g_tx_exited);
}
