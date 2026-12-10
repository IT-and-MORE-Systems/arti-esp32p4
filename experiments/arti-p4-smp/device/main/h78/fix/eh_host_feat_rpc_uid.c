/* SPDX-License-Identifier: Apache-2.0 */
/* uid allocator + sync/async correlation tables (keyed by uid). */

#include <inttypes.h>
#include "esp_timer.h"
#include <string.h>

#include "eh_host_feat_rpc_priv.h"

static uint32_t             g_uid;
static eh_host_port_mutex_t       *g_uid_mtx;

static eh_host_port_mutex_t       *g_sync_mtx;
static eh_rpc_sync_slot_t   g_sync_tbl[EH_RPC_MAX_SYNC_TXN];

static eh_host_port_mutex_t       *g_async_mtx;
static eh_rpc_async_slot_t  g_async_tbl[EH_RPC_MAX_ASYNC_TXN];

/* These three small locks belong to the RPC engine, across restart.
 * A caller may still be unwinding its wait after deinit. */
int eh_rpc_uid_init(void)
{
    if (!g_uid_mtx)   g_uid_mtx   = eh_host_port_mutex_create();
    if (!g_sync_mtx)  g_sync_mtx  = eh_host_port_mutex_create();
    if (!g_async_mtx) g_async_mtx = eh_host_port_mutex_create();
    return g_uid_mtx && g_sync_mtx && g_async_mtx ? 0 : -1;
}

void eh_rpc_uid_deinit(void)
{
    eh_rpc_corr_cleanup_all();
}

uint32_t eh_rpc_uid_alloc(void)
{
    uint32_t uid;
    eh_host_port_mutex_lock(g_uid_mtx);
    /* Never recycle a wire UID while an old reply could still arrive. */
    uid = g_uid == UINT32_MAX ? 0 : ++g_uid;
    eh_host_port_mutex_unlock(g_uid_mtx);
    return uid;
}

int eh_rpc_sync_register(uint32_t uid, void (*release_response)(void *))
{
    int ret = -1;
    eh_host_port_sem_t *sem = eh_host_port_sem_create();
    if (!sem) {
        return -1;
    }

    eh_host_port_mutex_lock(g_sync_mtx);
    for (size_t i = 0; i < EH_RPC_MAX_SYNC_TXN; ++i) {
        if (g_sync_tbl[i].uid == 0) {
            g_sync_tbl[i].uid = uid;
            g_sync_tbl[i].sem = sem;
            g_sync_tbl[i].release_response = release_response;
            ret = 0;
            break;
        }
    }
    eh_host_port_mutex_unlock(g_sync_mtx);

    if (ret != 0) {
        eh_host_port_sem_destroy(sem);
        ESP_LOGW("eh_host_feat_rpc", "sync_register: table full (uid=%" PRIu32 ")", uid);
    }
    return ret;
}

int eh_rpc_sync_wait(uint32_t uid, uint32_t timeout_ms, void **out_ctrl_cmd)
{
    eh_host_port_sem_t *sem = NULL;
    size_t slot = (size_t)-1;

    eh_host_port_mutex_lock(g_sync_mtx);
    for (size_t i = 0; i < EH_RPC_MAX_SYNC_TXN; ++i) {
        if (g_sync_tbl[i].uid == uid) {
            sem = g_sync_tbl[i].sem;
            slot = i;
            break;
        }
    }
    eh_host_port_mutex_unlock(g_sync_mtx);

    if (!sem) {
        return -1;
    }

    (void)eh_host_port_sem_wait_ms(sem, timeout_ms);

    /* A semaphore is only a wakeup. The lock decides whether the first
     * completion or the timeout owns the terminal outcome. */
    eh_host_port_mutex_lock(g_sync_mtx);
    eh_rpc_sync_slot_t terminal = g_sync_tbl[slot];
    void *response = terminal.response;
    int rc = response ? 0 : -1;
    memset(&g_sync_tbl[slot], 0, sizeof(g_sync_tbl[slot]));
    eh_host_port_mutex_unlock(g_sync_mtx);
    eh_host_port_sem_destroy(sem);
    if (out_ctrl_cmd) {
        *out_ctrl_cmd = response;
    } else if (response) {
        terminal.release_response(response);
    }
    return rc;
}

void eh_rpc_sync_clear(uint32_t uid)
{
    /* Only the registrar can roll back a failed admission. No waiter has
     * started, and this UID will never be issued to another request. */
    eh_host_port_mutex_lock(g_sync_mtx);
    for (size_t i = 0; i < EH_RPC_MAX_SYNC_TXN; ++i) {
        if (g_sync_tbl[i].uid == uid) {
            eh_rpc_sync_slot_t discarded = g_sync_tbl[i];
            memset(&g_sync_tbl[i], 0, sizeof(g_sync_tbl[i]));
            eh_host_port_mutex_unlock(g_sync_mtx);
            eh_host_port_sem_destroy(discarded.sem);
            if (discarded.response) discarded.release_response(discarded.response);
            return;
        }
    }
    eh_host_port_mutex_unlock(g_sync_mtx);
}

int eh_rpc_sync_post(uint32_t uid, void *ctrl_cmd)
{
    int rc = -1;
    eh_host_port_mutex_lock(g_sync_mtx);
    for (size_t i = 0; i < EH_RPC_MAX_SYNC_TXN; ++i) {
        eh_rpc_sync_slot_t *slot = &g_sync_tbl[i];
        if (slot->uid == uid && slot->sem && !slot->complete) {
            slot->response = ctrl_cmd;
            slot->complete = true;
            eh_host_port_sem_post(slot->sem);
            rc = 0; /* Accepted ownership, including a NULL failure response. */
            break;
        }
    }
    eh_host_port_mutex_unlock(g_sync_mtx);
    return rc; /* On rejection, dispatch_rx retains and frees the response. */
}

static void async_timeout_handler(void *arg);

int eh_rpc_async_admit(uint32_t uid, int32_t msg_id, void *request,
                       eh_rpc_async_cb_t cb, void *cb_ctx, uint32_t timeout_ms)
{
    esp_timer_handle_t timer = NULL;
    if (timeout_ms) {
        esp_timer_create_args_t cfg = {
            .callback = async_timeout_handler, .arg = (void *)(uintptr_t)uid,
            .name = "eh_rpc_async",
        };
        if (esp_timer_create(&cfg, &timer) != ESP_OK) return -1;
    }

    /* A timer or a fast RX completion cannot see a provisional slot. */
    int rc = -1;
    bool armed = false;
    eh_host_port_mutex_lock(g_async_mtx);
    for (size_t i = 0; i < EH_RPC_MAX_ASYNC_TXN; ++i) {
        if (g_async_tbl[i].uid) continue;
        if (timer) {
            if (esp_timer_start_once(timer, (uint64_t)timeout_ms * 1000) != ESP_OK) break;
            armed = true;
        }
        rc = eh_rpc_tx_enqueue_uid(uid, msg_id, request);
        if (rc == 0) {
            g_async_tbl[i] = (eh_rpc_async_slot_t){ .uid = uid, .cb = cb, .cb_ctx = cb_ctx,
                                                     .timer = timer, .timer_armed = armed };
        }
        break;
    }
    eh_host_port_mutex_unlock(g_async_mtx);
    if (rc != 0 && timer) {
        if (armed) esp_timer_stop(timer);
        esp_timer_delete(timer);
    }
    return rc;
}

int eh_rpc_async_dispatch(uint32_t uid, void *ctrl_cmd)
{
    eh_rpc_async_cb_t cb = NULL;
    void *cb_ctx = NULL;
    bool timer_armed = false;
    esp_timer_handle_t tmr = NULL;

    eh_host_port_mutex_lock(g_async_mtx);
    for (size_t i = 0; i < EH_RPC_MAX_ASYNC_TXN; ++i) {
        if (g_async_tbl[i].uid == uid) {
            cb          = g_async_tbl[i].cb;
            cb_ctx      = g_async_tbl[i].cb_ctx;
            timer_armed = g_async_tbl[i].timer_armed;
            tmr         = g_async_tbl[i].timer;
            memset(&g_async_tbl[i], 0, sizeof(g_async_tbl[i]));
            break;
        }
    }
    eh_host_port_mutex_unlock(g_async_mtx);

    if (!cb) {
        return -1;
    }
    if (timer_armed && tmr) {
        esp_timer_stop(tmr);
        esp_timer_delete(tmr);
    }

    cb(ctrl_cmd, cb_ctx, EH_RPC_STATUS_OK);
    return 0;
}

int eh_rpc_async_dispatch_fail(uint32_t uid, int status)
{
    eh_rpc_async_cb_t cb = NULL;
    void *cb_ctx = NULL;
    bool timer_armed = false;
    esp_timer_handle_t tmr = NULL;

    eh_host_port_mutex_lock(g_async_mtx);
    for (size_t i = 0; i < EH_RPC_MAX_ASYNC_TXN; ++i) {
        if (g_async_tbl[i].uid == uid) {
            cb          = g_async_tbl[i].cb;
            cb_ctx      = g_async_tbl[i].cb_ctx;
            timer_armed = g_async_tbl[i].timer_armed;
            tmr         = g_async_tbl[i].timer;
            memset(&g_async_tbl[i], 0, sizeof(g_async_tbl[i]));
            break;
        }
    }
    eh_host_port_mutex_unlock(g_async_mtx);

    if (!cb) {
        return -1;
    }
    if (timer_armed && tmr) {
        esp_timer_stop(tmr);
        esp_timer_delete(tmr);
    }

    cb(NULL, cb_ctx, status);
    return 0;
}

static void async_timeout_handler(void *arg)
{
    uint32_t uid = (uint32_t)(uintptr_t)arg;

    eh_rpc_async_cb_t cb = NULL;
    void *cb_ctx = NULL;
    esp_timer_handle_t tmr = NULL;
    eh_host_port_mutex_lock(g_async_mtx);
    for (size_t i = 0; i < EH_RPC_MAX_ASYNC_TXN; ++i) {
        if (g_async_tbl[i].uid == uid) {
            cb     = g_async_tbl[i].cb;
            cb_ctx = g_async_tbl[i].cb_ctx;
            if (g_async_tbl[i].timer_armed) {
                tmr = g_async_tbl[i].timer;
            }
            memset(&g_async_tbl[i], 0, sizeof(g_async_tbl[i]));
            break;
        }
    }
    eh_host_port_mutex_unlock(g_async_mtx);

    if (tmr) {
        esp_timer_delete(tmr);
    }

    if (cb) {
        cb(NULL, cb_ctx, EH_RPC_STATUS_TIMEOUT);
    }
}

void eh_rpc_corr_cleanup_all(void)
{
    eh_host_port_mutex_lock(g_sync_mtx);
    for (size_t i = 0; i < EH_RPC_MAX_SYNC_TXN; ++i) {
        if (g_sync_tbl[i].sem && !g_sync_tbl[i].complete) {
            g_sync_tbl[i].complete = true;
            eh_host_port_sem_post(g_sync_tbl[i].sem);
        }
    }
    eh_host_port_mutex_unlock(g_sync_mtx);

    /* Claim each callback once outside the table lock. A concurrent RX or
     * timeout that already claimed it is its sole completion owner. */
    for (size_t i = 0; i < EH_RPC_MAX_ASYNC_TXN; ++i) {
        eh_host_port_mutex_lock(g_async_mtx);
        uint32_t uid = g_async_tbl[i].uid;
        eh_host_port_mutex_unlock(g_async_mtx);
        if (uid) eh_rpc_async_dispatch_fail(uid, EH_RPC_STATUS_TRANSPORT);
    }
}
