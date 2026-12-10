#include <stdatomic.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "esp_err.h"
#include "esp_heap_caps.h"
#include "esp_partition.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "nvs.h"
#include "nvs_flash.h"

/* #082 (LAB ONLY): the one owner of all flash access after boot.
 *
 * Every NVS operation on tor_state and every read, erase and write of tor_dir
 * runs on this task. Its stack is internal RAM, so callers may sit on PSRAM
 * stacks (Tokio workers). Guard state jobs are served before directory jobs,
 * and directory writes arrive in chunks of at most 64 KiB, so a Guard commit
 * waits for at most one directory chunk. The link-time wraps below refuse NVS
 * and partition writes from any other task. */

extern esp_err_t __real_nvs_set_blob(nvs_handle_t, const char *, const void *, size_t);
extern esp_err_t __real_nvs_commit(nvs_handle_t);
extern esp_err_t __real_nvs_flash_init_partition(const char *);
extern esp_err_t __real_nvs_open_from_partition(const char *, const char *, nvs_open_mode_t, nvs_handle_t *);
extern esp_err_t __real_esp_partition_write(const esp_partition_t *, size_t, const void *, size_t);
extern esp_err_t __real_esp_partition_write_raw(const esp_partition_t *, size_t, const void *, size_t);
extern esp_err_t __real_esp_partition_erase_range(const esp_partition_t *, size_t, size_t);

typedef int (*job_fn)(void *);
typedef struct { job_fn fn; void *arg; int rc; SemaphoreHandle_t done; const char *kind; size_t len; } job_t;

static TaskHandle_t owner;
static QueueHandle_t high, low;
static SemaphoreHandle_t work;
static atomic_uint denied;
static atomic_uint_least64_t n_jobs, n_state_sets, state_bytes, dir_erase_bytes, dir_write_bytes, dir_read_bytes, max_job_us, max_state_us, max_wait_us;
static uint16_t block_erases[256]; /* tor_dir 64 KiB blocks */
static bool markers;

static bool mine(void) { return owner && xTaskGetCurrentTaskHandle() == owner; }
static esp_err_t refuse(void) { atomic_fetch_add(&denied, 1); return ESP_ERR_NOT_SUPPORTED; }

esp_err_t __wrap_nvs_set_blob(nvs_handle_t h, const char *k, const void *v, size_t n) { return mine() ? __real_nvs_set_blob(h, k, v, n) : refuse(); }
esp_err_t __wrap_nvs_commit(nvs_handle_t h) { return mine() ? __real_nvs_commit(h) : refuse(); }
esp_err_t __wrap_nvs_flash_init_partition(const char *p) { return mine() ? __real_nvs_flash_init_partition(p) : refuse(); }
esp_err_t __wrap_nvs_open_from_partition(const char *p, const char *n, nvs_open_mode_t m, nvs_handle_t *h)
{ return mine() ? __real_nvs_open_from_partition(p, n, m, h) : refuse(); }
esp_err_t __wrap_esp_partition_write(const esp_partition_t *p, size_t o, const void *s, size_t n) { return mine() ? __real_esp_partition_write(p, o, s, n) : refuse(); }
esp_err_t __wrap_esp_partition_write_raw(const esp_partition_t *p, size_t o, const void *s, size_t n) { return mine() ? __real_esp_partition_write_raw(p, o, s, n) : refuse(); }
esp_err_t __wrap_esp_partition_erase_range(const esp_partition_t *p, size_t o, size_t n) { return mine() ? __real_esp_partition_erase_range(p, o, n) : refuse(); }
unsigned platform_storage_calls(void) { return atomic_load(&denied); }

static void bump_max(atomic_uint_least64_t *m, uint64_t v)
{
    uint64_t old = atomic_load(m);
    while (v > old && !atomic_compare_exchange_weak(m, &old, v)) {}
}

static void owner_task(void *arg)
{
    (void)arg;
    for (;;) {
        job_t *j = NULL;
        xSemaphoreTake(work, portMAX_DELAY);
        if (xQueueReceive(high, &j, 0) != pdTRUE && xQueueReceive(low, &j, 0) != pdTRUE) continue;
        if (markers && j->kind) printf("SG82 FLASH {\"op\":\"begin\",\"kind\":\"%s\",\"len\":%u}\n", j->kind, (unsigned)j->len);
        int64_t t = esp_timer_get_time();
        j->rc = j->fn(j->arg);
        uint64_t us = esp_timer_get_time() - t;
        if (markers && j->kind) printf("SG82 FLASH {\"op\":\"end\",\"kind\":\"%s\",\"rc\":%d,\"us\":%llu}\n", j->kind, j->rc, (unsigned long long)us);
        atomic_fetch_add(&n_jobs, 1);
        bump_max(&max_job_us, us);
        xSemaphoreGive(j->done);
    }
}

int flash_owner_start(bool with_markers)
{
    if (owner) return 0;
    markers = with_markers;
    high = xQueueCreate(4, sizeof(job_t *));
    low = xQueueCreate(4, sizeof(job_t *));
    work = xSemaphoreCreateCounting(8, 0);
    if (!high || !low || !work) return -1;
    /* Internal stack (xTaskCreate allocates from internal RAM), core 0. #082
     * measured at most 1.4 KiB used during NVS commits and tor_dir writes. */
    return xTaskCreatePinnedToCore(owner_task, "flashown", 4096, NULL, 6, &owner, 0) == pdPASS ? 0 : -2;
}

static int run(job_fn fn, void *arg, bool urgent, const char *kind, size_t len)
{
    if (!owner) return ESP_ERR_INVALID_STATE;
    if (mine()) return fn(arg);
    job_t j = {.fn = fn, .arg = arg, .rc = -1, .done = xSemaphoreCreateBinary(), .kind = kind, .len = len};
    if (!j.done) return ESP_ERR_NO_MEM;
    job_t *p = &j;
    int64_t t = esp_timer_get_time();
    if (xQueueSend(urgent ? high : low, &p, portMAX_DELAY) != pdTRUE) { vSemaphoreDelete(j.done); return ESP_FAIL; }
    xSemaphoreGive(work);
    xSemaphoreTake(j.done, portMAX_DELAY);
    bump_max(&max_wait_us, esp_timer_get_time() - t);
    vSemaphoreDelete(j.done);
    return j.rc;
}

/* ---- tor_state (NVS), the medium of tor-persist's durable manager ---- */
static nvs_handle_t handle;
static bool mounted;
typedef struct { bool provision; } mount_args;
static int do_mount(void *a)
{
    bool provision = ((mount_args *)a)->provision;
    const char *part = "tor_state";
    const esp_partition_t *p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, ESP_PARTITION_SUBTYPE_DATA_NVS, part);
    if (!p || p->address != 0x810000 || p->size != 0x40000) return ESP_ERR_INVALID_SIZE;
    if (handle) { nvs_close(handle); handle = 0; }
    if (mounted) {
        esp_err_t err = nvs_flash_deinit_partition(part);
        if (err != ESP_OK) return err;
        mounted = false;
    }
    esp_err_t err = nvs_flash_init_partition(part);
    if (err != ESP_OK) return err;
    mounted = true;
    if (!provision) {
        nvs_handle_t existing;
        err = nvs_open_from_partition(part, "arti", NVS_READONLY, &existing);
        if (err != ESP_OK) return err;
        nvs_close(existing);
    }
    return nvs_open_from_partition(part, "arti", NVS_READWRITE, &handle);
}
esp_err_t state_mount(bool provision) { mount_args a = {provision}; return run(do_mount, &a, true, NULL, 0); }

typedef struct { uint8_t *out; size_t *len; } get_args;
static int do_get(void *a) { get_args *g = a; return nvs_get_blob(handle, "snapshot", g->out, g->len); }
esp_err_t state_get(uint8_t *out, size_t *len) { get_args a = {out, len}; return run(do_get, &a, true, NULL, 0); }

typedef struct { const uint8_t *bytes; size_t len; } set_args;
static int do_set(void *a)
{
    set_args *s = a;
    int64_t t = esp_timer_get_time();
    esp_err_t rc = nvs_set_blob(handle, "snapshot", s->bytes, s->len);
    bump_max(&max_state_us, esp_timer_get_time() - t);
    atomic_fetch_add(&n_state_sets, 1);
    atomic_fetch_add(&state_bytes, s->len);
    return rc;
}
esp_err_t state_set(const uint8_t *bytes, size_t len) { set_args a = {bytes, len}; return run(do_set, &a, true, "state", len); }
static int do_commit(void *a) { (void)a; return nvs_commit(handle); }
esp_err_t state_commit(void) { return run(do_commit, NULL, true, NULL, 0); }

/* ---- tor_dir: two directory slots ---- */
static const esp_partition_t *dir_part(void)
{
    static const esp_partition_t *p;
    if (!p) p = esp_partition_find_first(ESP_PARTITION_TYPE_DATA, 0x40, "tor_dir");
    if (!p || p->address != 0x850000 || p->size != 0x1000000) return NULL;
    return p;
}
uint32_t tor_dir_size(void) { const esp_partition_t *p = dir_part(); return p ? p->size : 0; }

typedef struct { uint32_t off; void *buf; size_t len; } io_args;
/* #084: PSRAM targets and sources are moved in 2 KB pieces. esp_flash bounces an
 * external-RAM buffer through an internal one of up to 16 KB; 2 KB keeps the internal
 * RAM peak low. */
#define DIR_IO_PIECE 2048
static int do_read(void *a) { io_args *r = a; const esp_partition_t *p = dir_part(); if (!p) return ESP_ERR_NOT_FOUND;
    atomic_fetch_add(&dir_read_bytes, r->len);
    for (size_t done = 0; done < r->len; ) {
        size_t n = r->len - done < DIR_IO_PIECE ? r->len - done : DIR_IO_PIECE;
        esp_err_t rc = esp_partition_read(p, r->off + done, (uint8_t *)r->buf + done, n);
        if (rc != ESP_OK) return rc;
        done += n;
    }
    return ESP_OK; }
static int do_erase(void *a)
{
    io_args *r = a; const esp_partition_t *p = dir_part(); if (!p) return ESP_ERR_NOT_FOUND;
    esp_err_t rc = esp_partition_erase_range(p, r->off, r->len);
    if (rc == ESP_OK) {
        atomic_fetch_add(&dir_erase_bytes, r->len);
        for (uint32_t o = r->off; o < r->off + r->len; o += 4096) block_erases[o >> 16]++;
    }
    return rc;
}
static int do_write(void *a)
{
    io_args *r = a; const esp_partition_t *p = dir_part(); if (!p) return ESP_ERR_NOT_FOUND;
    for (size_t done = 0; done < r->len; ) {
        size_t n = r->len - done < DIR_IO_PIECE ? r->len - done : DIR_IO_PIECE;
        esp_err_t rc = esp_partition_write(p, r->off + done, (const uint8_t *)r->buf + done, n);
        if (rc != ESP_OK) return rc;
        done += n;
        atomic_fetch_add(&dir_write_bytes, n);
    }
    return ESP_OK;
}
int tor_dir_read(uint32_t off, void *buf, size_t len) { io_args a = {off, buf, len}; return run(do_read, &a, false, NULL, len); }
int tor_dir_erase(uint32_t off, size_t len) { io_args a = {off, NULL, len}; return run(do_erase, &a, false, "dir_erase", len); }
int tor_dir_write(uint32_t off, const void *buf, size_t len) { io_args a = {off, (void *)buf, len}; return run(do_write, &a, false, "dir_write", len); }

/* jobs, state sets, state bytes, dir erase bytes, dir write bytes, dir read bytes,
 * max job us, max state set us, max caller wait us, denied, owner stack low water,
 * most-erased tor_dir block count */
size_t flash_owner_stats(int64_t *out, size_t n)
{
    if (n < 12) return 0;
    out[0] = atomic_load(&n_jobs); out[1] = atomic_load(&n_state_sets); out[2] = atomic_load(&state_bytes);
    out[3] = atomic_load(&dir_erase_bytes); out[4] = atomic_load(&dir_write_bytes); out[5] = atomic_load(&dir_read_bytes);
    out[6] = atomic_load(&max_job_us); out[7] = atomic_load(&max_state_us); out[8] = atomic_load(&max_wait_us);
    out[9] = atomic_load(&denied); out[10] = owner ? (int64_t)uxTaskGetStackHighWaterMark(owner) : -1;
    uint16_t most = 0; for (unsigned i = 0; i < 256; i++) if (block_erases[i] > most) most = block_erases[i];
    out[11] = most;
    return 12;
}

/* NVS statistics of tor_state, read on the owner. */
typedef struct { size_t used, free_entries; } stats_args;
static int do_stats(void *a) { stats_args *s = a; nvs_stats_t st; esp_err_t rc = nvs_get_stats("tor_state", &st);
    if (rc == ESP_OK) { s->used = st.used_entries; s->free_entries = st.free_entries; } return rc; }
esp_err_t state_stats(size_t *used, size_t *free_entries)
{ stats_args a = {0, 0}; esp_err_t rc = run(do_stats, &a, true, NULL, 0); *used = a.used; *free_entries = a.free_entries; return rc; }

/* tor-persist's gate worker hooks are unused by the live client. */
void gate_set_begin(size_t len) { (void)len; }
void gate_set_end(void) {}
