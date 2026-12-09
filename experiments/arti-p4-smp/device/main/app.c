/* #086 headless SimpleGo lab device on the Waveshare ESP32-P4 (COM8, LAB ONLY).
 *
 * The SimpleGo core (read only) in TOR_STRICT with the Arti Tor transport
 * (components/simplego_tor). Start order as in simplego_core.h:
 *   platform and Tor transport registered, simplego_core_init, NVS,
 *   Wi-Fi through the ESP32-C6 (esp_hosted) with credentials and UTC from
 *   the CRC-checked 173-byte UART record (#052), sg_time_set (MANUAL),
 *   flash owner for tor_state and tor_dir (#082), simplego_core_load
 *   (the stored mode reaches transport_mode_changed), TOR_STRICT,
 *   simplego_core_run on this task.
 * There is no SNTP and no other direct traffic of the device's own.
 *
 * The serial console (CONFIG_SIMPLEGO_TEST_SERIAL_BY_DEVICE): this app reads
 * UART0 lines, handles its own commands (torcheck, report, mem, contacts,
 * loss) and hands every other line to simplego_core_test_line. Rows are
 * "SG86 {json}". Invitation links appear only in the private UART capture
 * ("SG86 LINK"); message texts never appear (length and a 64-bit FNV-1a
 * hash only). */
#include <inttypes.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "driver/uart.h"
#include "eh_host_core.h"
#include "eh_host_event.h"
#include "eh_host_sys.h"
#include "eh_host_wifi.h"
#include "esp_app_desc.h"
#include "esp_chip_info.h"
#include "esp_event.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_private/esp_clk.h"
#include "esp_psram.h"
#include "esp_rom_crc.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"
#include "nvs_flash.h"
#include "sg_platform.h"
#include "sg_time.h"
#include "sg_transport.h"
#include "simplego_core.h"
#include "simplego_tor.h"

extern void lab_event(const char *, int64_t);
extern void lab_phase(unsigned, unsigned);
extern void lab_alloc_failed(size_t, uint32_t, const char *);
extern unsigned lab_alloc_failures(void);
extern int network_resolver_test(void);
extern int flash_owner_start(bool markers);
extern unsigned platform_storage_calls(void);
extern void h78_emit(unsigned);
extern void sgtor_service_check_targets(void);
extern void sgtor_service_report(uint32_t tag);
extern size_t sgtor_service_heap(uint64_t *out, size_t n);

/* IDF 6.1 selects esp_wifi_remote_set_storage; Hosted's glue is an
 * unconditional ESP_OK. Use its real request/response path (#052). */
esp_err_t __wrap_esp_wifi_remote_set_storage(wifi_storage_t storage) { return eh_host_wifi_set_storage(storage); }

/* ------------------------------------------------------------------ */
/* Wi-Fi station (#052/#078/#082)                                      */
/* ------------------------------------------------------------------ */
static EventGroupHandle_t state;
static atomic_uint epoch;
static atomic_uint reconnects;
static atomic_bool loss_requested;
enum { GOT_IP = 1, LOST = 2, BUS_FAILED = 4 };

unsigned network_epoch(void) { return atomic_load(&epoch); }

static void disconnect_worker(void *arg)
{
    (void)arg;
    lab_event("loss_disconnect_rc", esp_wifi_disconnect());
    vTaskDelete(NULL);
}
/* A local WLAN loss (D6): the station disconnects, the rejoin worker brings
 * it back with its backoff. */
int network_request_loss(void)
{
    if (atomic_exchange(&loss_requested, true)) return -1;
    if (xTaskCreate(disconnect_worker, "local-loss", 4096, NULL, 4, NULL) == pdPASS) return 0;
    atomic_store(&loss_requested, false);
    return -1;
}

static void event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    (void)data;
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        atomic_store(&epoch, (atomic_load(&epoch) + 2u) | 1u);
        xEventGroupSetBits(state, GOT_IP);
        simplego_tor_network_changed(true);
    } else if ((base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) ||
               (base == IP_EVENT && id == IP_EVENT_STA_LOST_IP) ||
               (base == EH_HOST_EVENT && (id == EH_HOST_EVENT_TRANSPORT_FAILURE || id == EH_HOST_EVENT_TRANSPORT_DOWN))) {
        bool was_up = xEventGroupGetBits(state) & GOT_IP;
        atomic_store(&epoch, (atomic_load(&epoch) + 2u) & ~1u);
        xEventGroupClearBits(state, GOT_IP);
        xEventGroupSetBits(state, base == EH_HOST_EVENT ? BUS_FAILED : LOST);
        if (was_up) simplego_tor_network_changed(false);
    }
}

/* Rejoin after a station loss: 1, 2, 4, 8, 15 s, then one attempt per 20 s. */
static void reconnect_worker(void *arg)
{
    (void)arg;
    static const uint16_t backoff_ms[] = {1000, 2000, 4000, 8000, 15000};
    for (;;) {
        EventBits_t bits = xEventGroupWaitBits(state, LOST | BUS_FAILED, pdTRUE, pdFALSE, portMAX_DELAY);
        if (bits & BUS_FAILED) { lab_event("bus_failed", 1); break; }
        lab_event("station_lost", atomic_load(&epoch));
        for (unsigned attempt = 1;; attempt++) {
            vTaskDelay(pdMS_TO_TICKS(attempt <= 5 ? backoff_ms[attempt - 1] : 20000));
            if (xEventGroupGetBits(state) & GOT_IP) break;
            int64_t t = esp_timer_get_time();
            if (esp_wifi_connect() != ESP_OK) continue;
            EventBits_t got = xEventGroupWaitBits(state, GOT_IP, pdFALSE, pdFALSE, pdMS_TO_TICKS(20000));
            if (got & GOT_IP) {
                atomic_fetch_add(&reconnects, 1);
                lab_event("station_reconnected", attempt);
                lab_event("reconnect_us", esp_timer_get_time() - t);
                break;
            }
        }
        atomic_store(&loss_requested, false);
    }
    vTaskDelete(NULL);
}

static void clear_private(void *data, size_t n)
{
    volatile uint8_t *p = data;
    while (n--) *p++ = 0;
}

/* Binary record: magic, lengths, padded SSID/passphrase, unused endpoint
 * fields, little-endian UTC milliseconds, run mode, CRC-32. No echo. */
static int provision(uint8_t buf[173])
{
    int64_t until = esp_timer_get_time() + 60000000;
    size_t pos = 0;
    if (uart_flush_input(UART_NUM_0) != ESP_OK) return 50;
    puts("SG52 INPUT");
    fflush(stdout);
    while (pos < 173 && esp_timer_get_time() < until) {
        int n = uart_read_bytes(UART_NUM_0, buf + pos, 173 - pos, pdMS_TO_TICKS(100));
        if (n < 0) return 51;
        pos += n;
    }
    if (pos != 173) return 52;
    if (memcmp(buf, "SG52", 4)) return 53;
    uint32_t crc;
    memcpy(&crc, buf + 169, sizeof(crc));
    if (esp_rom_crc32_le(0, buf, 169) != crc) return 54;
    if (!buf[4] || buf[4] > 32 || buf[5] > 64) return 55;
    return 0;
}

#define CHECK(call, code) do { if ((call) != 0) return (code); } while (0)
/* Station up with the credentials of the record; *utc_ms gets its UTC. */
static int wifi_up(int64_t *utc_ms)
{
    uint8_t input[173] = {0};
    wifi_config_t config = {0};
    esp_event_base_t bases[] = {EH_HOST_EVENT, WIFI_EVENT, IP_EVENT};
    state = xEventGroupCreate();
    if (!state) return 2;
    CHECK(esp_netif_init(), 3);
    CHECK(esp_event_loop_create_default(), 4);
    for (unsigned i = 0; i < 3; i++)
        CHECK(esp_event_handler_instance_register(bases[i], ESP_EVENT_ANY_ID, event, NULL, NULL), 5);
    CHECK(eh_host_init(NULL), 6);
    CHECK(eh_host_connect_to_slave(), 7);
    h78_emit(0);
    if (!esp_netif_create_default_wifi_sta()) return 9;
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    init.nvs_enable = 0;
    CHECK(esp_wifi_init(&init), 10);
    CHECK(esp_wifi_set_storage(WIFI_STORAGE_RAM), 11);
    CHECK(esp_wifi_set_mode(WIFI_MODE_STA), 12);
    CHECK(uart_driver_install(UART_NUM_0, 4096, 0, 0, NULL, 0), 13);
    int rc = provision(input);
    if (rc) { clear_private(input, sizeof(input)); return rc; }
    int64_t received = esp_timer_get_time();
    memcpy(config.sta.ssid, input + 6, input[4]);
    memcpy(config.sta.password, input + 38, input[5]);
    memcpy(utc_ms, input + 160, sizeof(*utc_ms));
    clear_private(input, sizeof(input));
    rc = esp_wifi_set_config(WIFI_IF_STA, &config);
    clear_private(&config, sizeof(config));
    CHECK(rc, 15);
    CHECK(esp_wifi_start(), 16);
    int64_t start = esp_timer_get_time();
    CHECK(esp_wifi_connect(), 17);
    EventBits_t bits = xEventGroupWaitBits(state, GOT_IP | LOST | BUS_FAILED, pdFALSE, pdFALSE, pdMS_TO_TICKS(20000));
    if ((bits & (GOT_IP | LOST | BUS_FAILED)) != GOT_IP) return 18;
    lab_event("station_ip_us", esp_timer_get_time() - start);
    *utc_ms += (esp_timer_get_time() - received) / 1000;
    if (xTaskCreate(reconnect_worker, "rejoin", 4096, NULL, 4, NULL) != pdPASS) return 19;
    return 0;
}

/* ------------------------------------------------------------------ */
/* Memory rows (E)                                                     */
/* ------------------------------------------------------------------ */
static size_t idle_wifi_internal;   /* internal free with Wi-Fi up, before core and Tor */
static size_t idle_wifi_psram;

void mem_row(const char *tag)
{
    multi_heap_info_t in, ps;
    heap_caps_get_info(&in, MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL);
    heap_caps_get_info(&ps, MALLOC_CAP_8BIT | MALLOC_CAP_SPIRAM);
    uint64_t tor[3] = {0};
    sgtor_service_heap(tor, 3);
    sg_transport_status_t st = {0};
    simplego_tor_transport()->status(&st);
    printf("SG86 {\"event\":\"mem\",\"tag\":\"%s\",\"s\":%" PRId64 ",\"internal\":[%zu,%zu,%zu],"
           "\"psram\":[%zu,%zu,%zu],\"idle_wifi\":[%zu,%zu],\"tor_heap\":[%" PRIu64 ",%" PRIu64 ",%" PRIu64 "],"
           "\"dma\":%zu,\"tor_state\":%d,\"contacts\":%d,\"alloc_fail\":%u}\n",
           tag, esp_timer_get_time() / 1000000, in.total_free_bytes, in.minimum_free_bytes, in.largest_free_block,
           ps.total_free_bytes, ps.minimum_free_bytes, ps.largest_free_block, idle_wifi_internal, idle_wifi_psram,
           tor[0], tor[1], tor[2], heap_caps_get_free_size(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL),
           (int)st.state, sg_contact_count(), lab_alloc_failures());
}

static atomic_int fast_samples;     /* 1 s rows while a contact handshake runs */
static void mem_task(void *arg)
{
    (void)arg;
    int64_t next = 0;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(1000));
        if (atomic_load(&fast_samples) > 0) {
            atomic_fetch_sub(&fast_samples, 1);
            mem_row("handshake");
        } else if (esp_timer_get_time() >= next) {
            next = esp_timer_get_time() + 30000000;
            mem_row("tick");
        }
    }
}

/* ------------------------------------------------------------------ */
/* Core events                                                         */
/* ------------------------------------------------------------------ */
static QueueHandle_t events;

static uint64_t fnv64(const char *s)
{
    uint64_t h = 1469598103934665603ull;
    for (; *s; ++s) h = (h ^ (uint8_t)*s) * 1099511628211ull;
    return h;
}

static void on_core_event(const sg_event_t *evt, void *ctx)
{
    (void)ctx;
    if (evt->type == SG_EVT_ENTROPY_FAILED) {
        puts("SG86 {\"event\":\"entropy_failed\"}");
        return;
    }
    bool important = evt->type != SG_EVT_BOOT_STATUS && evt->type != SG_EVT_UPDATE_STATUS;
    if (xQueueSend(events, evt, important ? pdMS_TO_TICKS(200) : 0) != pdTRUE && important)
        printf("SG86 {\"event\":\"event_dropped\",\"type\":%d}\n", (int)evt->type);
}

static void event_task(void *arg)
{
    (void)arg;
    static sg_event_t e;
    static char full[2048];
    for (;;) {
        if (xQueueReceive(events, &e, portMAX_DELAY) != pdTRUE) continue;
        int64_t s = esp_timer_get_time() / 1000;
        switch (e.type) {
        case SG_EVT_MESSAGE:
            printf("SG86 {\"event\":\"msg\",\"ms\":%" PRId64 ",\"c\":%d,\"out\":%s,\"seq\":%" PRIu32 ",\"st\":%d,"
                   "\"len\":%u,\"h\":\"%016" PRIx64 "\"}\n", s, e.contact_idx, e.is_outgoing ? "true" : "false",
                   e.msg_seq, (int)e.status, (unsigned)strlen(e.text), fnv64(e.text));
            break;
        case SG_EVT_DELIVERY_STATUS:
            printf("SG86 {\"event\":\"delivery\",\"ms\":%" PRId64 ",\"c\":%d,\"seq\":%" PRIu32 ",\"st\":%d}\n",
                   s, e.contact_idx, e.msg_seq, (int)e.status);
            break;
        case SG_EVT_SHOW_QR:
            printf("SG86 LINK %s\n", e.text);
            printf("SG86 {\"event\":\"invite\",\"ms\":%" PRId64 ",\"len\":%u}\n", s, (unsigned)strlen(e.text));
            break;
        case SG_EVT_SHOW_QR_FULL:
            if (smp_get_qr_full(full, sizeof(full)) > 0) printf("SG86 LINKFULL %s\n", full);
            clear_private(full, sizeof(full));
            break;
        case SG_EVT_CONNECT_SCANNED:
            atomic_store(&fast_samples, 90);
            mem_row("scanned");
            printf("SG86 {\"event\":\"connect_scanned\",\"ms\":%" PRId64 ",\"c\":%d}\n", s, e.contact_idx);
            break;
        case SG_EVT_CONNECT_NAME:
            printf("SG86 {\"event\":\"connect_name\",\"ms\":%" PRId64 ",\"c\":%d}\n", s, e.contact_idx);
            break;
        case SG_EVT_CONNECT_DONE:
            mem_row("connected");
            printf("SG86 {\"event\":\"connect_done\",\"ms\":%" PRId64 ",\"c\":%d,\"pq\":%d}\n", s, e.contact_idx,
                   (int)sg_contact_pq_status(e.contact_idx));
            break;
        case SG_EVT_LINK_PASTE:
            atomic_store(&fast_samples, 120);
            printf("SG86 {\"event\":\"link_fetch\",\"ms\":%" PRId64 ",\"rc\":%d}\n", s, smp_request_link_fetch(e.text));
            break;
        case SG_EVT_LINK_PREVIEW:
            printf("SG86 {\"event\":\"link_preview\",\"ms\":%" PRId64 ",\"kind\":%d}\n", s, e.contact_idx);
            break;
        case SG_EVT_LINK_CONFIRM:
            atomic_store(&fast_samples, 120);
            mem_row("join");
            smp_request_link_join();
            printf("SG86 {\"event\":\"link_join\",\"ms\":%" PRId64 "}\n", s);
            break;
        case SG_EVT_LINK_DONE:
            printf("SG86 {\"event\":\"link_done\",\"ms\":%" PRId64 ",\"c\":%d}\n", s, e.contact_idx);
            break;
        case SG_EVT_LINK_ERROR:
            printf("SG86 {\"event\":\"link_error\",\"ms\":%" PRId64 ",\"len\":%u}\n", s, (unsigned)strlen(e.text));
            break;
        case SG_EVT_UPDATE_STATUS:
        case SG_EVT_BOOT_STATUS:
            /* Status texts of the core (no names or keys). */
            printf("SG86 {\"event\":\"%s\",\"ms\":%" PRId64 ",\"p\":%d,\"text\":\"", e.type == SG_EVT_BOOT_STATUS ? "boot_status" : "status",
                   s, e.progress);
            for (const char *p = e.text; *p; ++p) if (*p != '"' && *p != '\\' && (uint8_t)*p >= 0x20) putchar(*p);
            puts("\"}");
            break;
        default:
            printf("SG86 {\"event\":\"core_event\",\"ms\":%" PRId64 ",\"type\":%d,\"c\":%d}\n", s, (int)e.type, e.contact_idx);
            break;
        }
        clear_private(&e, sizeof(e));
    }
}

/* ------------------------------------------------------------------ */
/* Serial console                                                      */
/* ------------------------------------------------------------------ */
static void contacts_row(void)
{
    printf("SG86 {\"event\":\"contacts\",\"count\":%d,\"slots\":[", sg_contact_count());
    bool first = true;
    for (int i = 0; i < SG_MAX_CONTACTS; i++) {
        if (!sg_contact_is_active(i)) continue;
        printf("%s{\"c\":%d,\"state\":%d,\"pq\":%d}", first ? "" : ",", i, (int)sg_contact_state(i),
               (int)sg_contact_pq_status(i));
        first = false;
    }
    printf("],\"mode\":%d}\n", (int)simplego_core_transport_mode());
}

/* torcheck and report run Rust code that needs more stack than the console
 * task has (#086 d1-r1: a stack protection fault in the console task). They
 * run on this worker, whose 48 KiB stack is in PSRAM (no flash access). */
static QueueHandle_t tor_jobs;
static void tor_job_task(void *arg)
{
    (void)arg;
    uint8_t job;
    for (;;) {
        if (xQueueReceive(tor_jobs, &job, portMAX_DELAY) != pdTRUE) continue;
        if (job == 1) sgtor_service_check_targets();
        else if (job == 2) sgtor_service_report(0);
    }
}
static void tor_job(uint8_t job)
{
    if (!tor_jobs || xQueueSend(tor_jobs, &job, 0) != pdTRUE) printf("SG86 {\"event\":\"job_refused\",\"job\":%u}\n", job);
}

static void console_line(char *line)
{
    if (strcmp(line, "torcheck") == 0) tor_job(1);
    else if (strcmp(line, "report") == 0) tor_job(2);
    else if (strcmp(line, "mem") == 0) mem_row("asked");
    else if (strcmp(line, "contacts") == 0) contacts_row();
    else if (strcmp(line, "loss") == 0) printf("SG86 {\"event\":\"loss\",\"rc\":%d}\n", network_request_loss());
    else if (!simplego_core_test_line(line)) printf("SG86 {\"event\":\"unknown_line\",\"len\":%u}\n", (unsigned)strlen(line));
}

static void console_task(void *arg)
{
    (void)arg;
    static char line[2048];
    size_t n = 0;
    uint8_t c;
    for (;;) {
        if (uart_read_bytes(UART_NUM_0, &c, 1, pdMS_TO_TICKS(200)) != 1) continue;
        if (c != '\r' && c != '\n') {
            if (n < sizeof(line) - 1) line[n++] = (char)c;
            continue;
        }
        if (n == 0) continue;
        line[n] = '\0';
        console_line(line);
        clear_private(line, n);
        n = 0;
    }
}

/* ------------------------------------------------------------------ */
/* Platform for the core                                               */
/* ------------------------------------------------------------------ */
static bool network_up(void) { return state && (xEventGroupGetBits(state) & GOT_IP); }

static void transport_mode_changed(sg_transport_mode_t mode)
{
    int rc = mode == SG_TRANSPORT_TOR_STRICT ? simplego_tor_start() : simplego_tor_stop(400);
    printf("SG86 {\"event\":\"mode_changed\",\"mode\":%d,\"rc\":%d,\"ms\":%" PRId64 "}\n", (int)mode, rc,
           esp_timer_get_time() / 1000);
}

static const sg_platform_t platform = {
    .network_up = network_up,
    .transport_mode_changed = transport_mode_changed,
};

static void fail(const char *what, int rc)
{
    printf("SG27 {\"event\":\"result\",\"status\":\"FAIL\",\"reason\":\"%s\",\"rc\":%d}\n", what, rc);
}

void app_main(void)
{
    esp_chip_info_t chip;
    esp_chip_info(&chip);
    uint32_t flash_bytes = 0;
    esp_flash_get_physical_size(NULL, &flash_bytes);
    const esp_app_desc_t *app = esp_app_get_description();
    printf("SG27 {\"event\":\"reset_reason\",\"code\":%d}\n", (int)esp_reset_reason());
    printf("SG27 {\"event\":\"boot\",\"experiment\":\"086\",\"board\":\"waveshare-p4-poe\",\"elf_sha256\":\"");
    for (unsigned i = 0; i < sizeof(app->app_elf_sha256); ++i) printf("%02x", app->app_elf_sha256[i]);
    printf("\",\"flash_bytes\":%" PRIu32 ",\"psram_bytes\":%zu,\"cpu_hz\":%d,\"revision\":%u,\"core\":\"%s\"}\n",
           flash_bytes, esp_psram_get_size(), esp_clk_cpu_freq(), chip.revision, simplego_core_version());
    /* Logs: the core's own (no secrets by design); IDF's Wi-Fi and netif logs
     * (network names, addresses) stay off. */
    esp_log_level_set("*", ESP_LOG_WARN);
    esp_log_level_set("wifi", ESP_LOG_NONE);
    esp_log_level_set("wifi_init", ESP_LOG_NONE);
    esp_log_level_set("esp_netif_handlers", ESP_LOG_NONE);
    esp_log_level_set("esp_netif_lwip", ESP_LOG_NONE);
    heap_caps_register_failed_alloc_callback(lab_alloc_failed);
    if (flash_bytes != 32 * 1024 * 1024 || esp_psram_get_size() != 32 * 1024 * 1024) { fail("board", 1); return; }
    lab_phase(1, 0);

    simplego_core_set_platform(&platform);
    if (simplego_core_register_tor_transport(simplego_tor_transport()) != 0) { fail("register", 2); return; }
    simplego_tor_init();
    int rc = simplego_core_init();
    if (rc != 0) { fail("core_init", rc); return; }
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        lab_event("core_nvs_reformat", err);
        nvs_flash_erase();
        err = nvs_flash_init();
    }
    if (err != ESP_OK) { fail("nvs", err); return; }
    if (network_resolver_test() != 0) { fail("resolver", 25); return; }

    int64_t utc_ms = 0;
    rc = wifi_up(&utc_ms);
    if (rc) { fail("wifi", rc); return; }
    idle_wifi_internal = heap_caps_get_free_size(MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL);
    idle_wifi_psram = heap_caps_get_free_size(MALLOC_CAP_8BIT | MALLOC_CAP_SPIRAM);
    lab_phase(2, 0);
    sg_time_validity_t v = sg_time_set((time_t)(utc_ms / 1000), SG_TIME_SRC_MANUAL);
    lab_event("time_validity", v);
    if (flash_owner_start(true) != 0) { fail("flash_owner", 64); return; }

    events = xQueueCreate(24, sizeof(sg_event_t));
    if (!events || xTaskCreate(event_task, "sg86evt", 6144, NULL, 5, NULL) != pdPASS ||
        xTaskCreate(mem_task, "sg86mem", 4096, NULL, 3, NULL) != pdPASS) { fail("tasks", 3); return; }
    simplego_core_set_event_handler(on_core_event, NULL);
    if (simplego_core_load() != 0) { fail("core_load", 4); return; }
    if (simplego_core_transport_mode() != SG_TRANSPORT_TOR_STRICT) {
        rc = simplego_core_set_transport_mode(SG_TRANSPORT_TOR_STRICT, 10000);
        lab_event("set_tor_strict", rc);
    }
    if (simplego_core_transport_mode() != SG_TRANSPORT_TOR_STRICT) { fail("tor_strict", 5); return; }
    simplego_core_mount_storage();
    tor_jobs = xQueueCreate(4, 1);
    if (!tor_jobs || xTaskCreatePinnedToCoreWithCaps(tor_job_task, "sg86tor", 48 * 1024, NULL, 3, NULL, tskNO_AFFINITY,
                                                     MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) { fail("tor_jobs", 8); return; }
    if (xTaskCreate(console_task, "sg86con", 6144, NULL, 4, NULL) != pdPASS) { fail("console", 6); return; }
    mem_row("start");
    puts("SG86 {\"event\":\"core_run\"}");
    simplego_core_run();
    fail("core_run_returned", 7);
}
