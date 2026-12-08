#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "driver/uart.h"
#include "eh_host_core.h"
#include "eh_host_event.h"
#include "eh_host_sys.h"
#include "eh_host_wifi.h"
#include "esp_rom_crc.h"
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"

extern int network_resolver_test(void);
extern void lab_event(const char *, int64_t);
extern void lab_phase(unsigned, unsigned);
struct retirement;
extern int network_diagnostic(const uint8_t *, int64_t, unsigned, struct retirement **);
extern int network_retire(struct retirement **, uint32_t);

/* The station owner stays live through a delayed close. A missed deadline
 * rejects readmission even if a subsequent wait acknowledges retirement. */
static int await_retirement(struct retirement **owner)
{
    int rc = network_retire(owner, 12000);
    if (rc != 34) return rc;
    lab_event("retirement_timeout", 1);
    do { rc = network_retire(owner, 12000); } while (rc == 34);
    return rc == 0 ? 34 : rc;
}
extern uint32_t eh_host_mcu_transport_get_fw_version(void);
extern uint8_t eh_host_mcu_transport_get_chip_id(void);
extern int eh_host_mcu_transport_verify_chip_match(uint8_t);
extern bool eh_host_mcu_transport_peer_advertised_rpc_version(void);
extern uint32_t eh_host_mcu_transport_get_cp_transfer_size(void);
extern int eh_host_mcu_transport_nw_split_check(void);
extern uint8_t eh_host_mcu_transport_get_capabilities(void);
extern uint32_t eh_host_mcu_transport_get_ext_capabilities(void);
extern unsigned platform_storage_calls(void);
/* IDF 6.1 selects esp_wifi_remote_set_storage. Hosted 3.1.0 implements
 * that glue as an unconditional ESP_OK. Use its actual request/response path. */
esp_err_t __wrap_esp_wifi_remote_set_storage(wifi_storage_t storage)
{
    return eh_host_wifi_set_storage(storage);
}
int lab_profile(void) { return 'N'; }

static EventGroupHandle_t state;
static atomic_uint epoch;
enum { GOT_IP = 1, LOST = 2, BUS_FAILED = 4, DISCONNECT_ACK = 8, DISCONNECT_ERROR = 16 };
static atomic_bool loss_requested;
static int64_t loss_call_us;
static int64_t loss_event_us;
static void disconnect_worker(void *arg)
{
    loss_call_us = esp_timer_get_time();
    esp_err_t rc = esp_wifi_disconnect();
    xEventGroupSetBits(state, rc == ESP_OK ? DISCONNECT_ACK : DISCONNECT_ERROR);
    vTaskDelete(NULL);
}
int network_request_loss(void)
{
    if (atomic_exchange(&loss_requested, true)) return -1;
    if (xTaskCreate(disconnect_worker, "local-loss", 4096, NULL, 4, NULL) == pdPASS) return 0;
    atomic_store(&loss_requested, false);
    return -1;
}

unsigned network_epoch(void) { return atomic_load(&epoch); }

static void event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        unsigned previous = atomic_load(&epoch);
        atomic_store(&epoch, (previous + 2u) | 1u);
        xEventGroupSetBits(state, GOT_IP);
    } else if ((base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) ||
               (base == IP_EVENT && id == IP_EVENT_STA_LOST_IP) ||
               (base == EH_HOST_EVENT && (id == EH_HOST_EVENT_TRANSPORT_FAILURE || id == EH_HOST_EVENT_TRANSPORT_DOWN))) {
        if (base == WIFI_EVENT && atomic_load(&loss_requested)) loss_event_us = esp_timer_get_time();
        unsigned previous = atomic_load(&epoch);
        atomic_store(&epoch, (previous + 2u) & ~1u);
        xEventGroupClearBits(state, GOT_IP);
        xEventGroupSetBits(state, base == EH_HOST_EVENT ? BUS_FAILED : LOST);
    }
}

/* IDF reports stack high-water marks in bytes. Keep names out of UART. */
static void resources(unsigned phase)
{
    static TaskStatus_t tasks[32];
    unsigned count = uxTaskGetSystemState(tasks, 32, NULL);
    lab_event("resource_phase", phase);
    lab_event("dma_free", heap_caps_get_free_size(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL));
    lab_event("dma_largest", heap_caps_get_largest_free_block(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL));
    lab_event("dma_min", heap_caps_get_minimum_free_size(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL));
    for (unsigned i = 0; i < count; i++) {
        uint32_t hash = 2166136261u;
        for (const char *p = tasks[i].pcTaskName; *p; ++p) hash = (hash ^ (uint8_t)*p) * 16777619u;
        printf("SG52 STACK %u %08lx %lu\n", phase, (unsigned long)hash,
               (unsigned long)tasks[i].usStackHighWaterMark);
    }
}

static void clear_private(void *data, size_t n)
{
    volatile uint8_t *p = data;
    while (n--) *p++ = 0;
}

/* Binary payload: magic, lengths, padded SSID/passphrase, endpoint and both
 * identities, little-endian UTC milliseconds and diagnostic mode. No echo. */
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
    if (!buf[4] || buf[4] > 32 || buf[5] > 64 || buf[168] > 5) return 55;
    return 0;
}

#define CHECK(call, code) do { if ((call) != 0) { rc = code; goto cleanup; } } while (0)
int arti_runtime_probe(void)
{
    uint8_t input[173] = {0};
    wifi_config_t config = {0};
    int rc = 1;
    struct retirement *retirement = NULL;
    int physical = 0;
    bool uart = false, loop = false, hosted = false, wifi = false, started = false;
    esp_netif_t *netif = NULL;
    esp_event_handler_instance_t hooks[3] = {0};
    esp_event_base_t bases[] = {EH_HOST_EVENT, WIFI_EVENT, IP_EVENT};
    state = xEventGroupCreate();
    if (!state) return 2;
    resources(1);
    CHECK(esp_netif_init(), 3);
    CHECK(esp_event_loop_create_default(), 4);
    loop = true;
    for (unsigned i = 0; i < 3; i++)
        CHECK(esp_event_handler_instance_register(bases[i], ESP_EVENT_ANY_ID, event, NULL, &hooks[i]), 5);
    CHECK(network_resolver_test(), 25);
    CHECK(eh_host_init(NULL), 6);
    hosted = true;
    CHECK(eh_host_connect_to_slave(), 7);
    eh_host_coprocessor_fwver_t version = {0};
    unsigned boot_version = eh_host_mcu_transport_get_fw_version();
    lab_event("cp_boot_version", boot_version);
    lab_event("cp_chip", eh_host_mcu_transport_get_chip_id());
    lab_event("cp_rpc_tag", eh_host_mcu_transport_peer_advertised_rpc_version());
    lab_event("cp_transfer_size", eh_host_mcu_transport_get_cp_transfer_size());
    CHECK(eh_host_mcu_transport_verify_chip_match(eh_host_mcu_transport_get_chip_id()), 23);
    CHECK(eh_host_mcu_transport_nw_split_check(), 24);
    esp_err_t version_rc = eh_host_sys_get_cp_fw_version(&version);
    lab_event("cp_version_rc", version_rc);
    lab_event("cp_major", version.major1);
    lab_event("cp_minor", version.minor1);
    lab_event("cp_patch", version.patch1);
    lab_event("cp_caps", eh_host_mcu_transport_get_capabilities());
    lab_event("cp_ext_caps", eh_host_mcu_transport_get_ext_capabilities());
    /* Legacy peers can omit both version reports. RAM storage still requires a successful RPC. */
    netif = esp_netif_create_default_wifi_sta();
    if (!netif) { rc = 9; goto cleanup; }
    wifi_init_config_t init = WIFI_INIT_CONFIG_DEFAULT();
    init.nvs_enable = 0;
    CHECK(esp_wifi_init(&init), 10);
    wifi = true;
    esp_err_t storage = esp_wifi_set_storage(WIFI_STORAGE_RAM);
    lab_event("ram_storage_rc", storage);
    CHECK(storage, 11);
    lab_event("ram_storage_ack", 1);
    CHECK(esp_wifi_set_mode(WIFI_MODE_STA), 12);
    CHECK(uart_driver_install(UART_NUM_0, 512, 0, 0, NULL, 0), 13);
    uart = true;
    rc = provision(input);
    if (rc) goto cleanup;
    memcpy(config.sta.ssid, input + 6, input[4]);
    memcpy(config.sta.password, input + 38, input[5]);
    clear_private(input + 6, 96);
    CHECK(esp_wifi_set_config(WIFI_IF_STA, &config), 15);
    clear_private(&config, sizeof(config));
    CHECK(esp_wifi_start(), 16);
    started = true;
    int64_t start = esp_timer_get_time();
    CHECK(esp_wifi_connect(), 17);
    EventBits_t bits = xEventGroupWaitBits(state, GOT_IP | LOST | BUS_FAILED, pdFALSE, pdFALSE, pdMS_TO_TICKS(20000));
    if ((bits & (GOT_IP | LOST | BUS_FAILED)) != GOT_IP) { rc = 18; goto cleanup; }
    lab_event("station_ip_us", esp_timer_get_time() - start);
    lab_phase(2, 0);
    resources(2);
    int64_t ms;
    memcpy(&ms, input + 160, sizeof(ms));
    unsigned generation = network_epoch();
#ifdef SG58_STRESS
    extern int network_stress(const uint8_t *, int64_t);
    if (input[168] != 0) { rc = 61; goto cleanup; }
    rc = network_stress(input + 102, ms);
    if (rc == 65) goto retain_network;
    goto cleanup;
#endif
    rc = network_diagnostic(input + 102, ms, input[168], &retirement);
    if (input[168] == 4 || input[168] == 5) {
        int64_t terminal = esp_timer_get_time();
        if (!atomic_load(&loss_requested)) { if (!rc) rc = 56; goto cleanup; }
        bits = xEventGroupWaitBits(state, DISCONNECT_ACK | DISCONNECT_ERROR, pdFALSE, pdFALSE, pdMS_TO_TICKS(7000));
        if (!(bits & (DISCONNECT_ACK | DISCONNECT_ERROR))) {
            // The RPC still owns Hosted and its event group. This one-shot image
            // retains them until reset instead of racing a late completion.
            rc = 60;
            goto retain_network;
        }
        if (bits & DISCONNECT_ACK)
            bits = xEventGroupWaitBits(state, LOST | BUS_FAILED, pdFALSE, pdFALSE, pdMS_TO_TICKS(1500));
        // The caller already consumed rc and confirmed the station event. Serialize
        // the evidence after phase 5 before reporting the captured logical timing.
        physical = await_retirement(&retirement);
        if (physical) { rc = physical; goto cleanup; }
        lab_event("loss_result", rc);
        lab_event("loss_bits", bits);
        lab_event("loss_call_to_return_us", terminal - loss_call_us);
        lab_event("loss_event_to_return_us", loss_event_us ? terminal - loss_event_us : 0);
        // EOF/reset can terminate the actual link before the station callback invalidates its epoch.
        if ((rc != 30 && rc != 39 && rc != 42 && rc != 45) || generation == network_epoch() ||
                !(bits & DISCONNECT_ACK) || !(bits & LOST) || (bits & (DISCONNECT_ERROR | BUS_FAILED))) {
            rc = 57;
            goto cleanup;
        }
        lab_event("station_loss_observed", 1);
        vTaskDelay(pdMS_TO_TICKS(15000));
        xEventGroupClearBits(state, LOST | GOT_IP);
        CHECK(esp_wifi_connect(), 58);
        bits = xEventGroupWaitBits(state, GOT_IP | LOST | BUS_FAILED, pdFALSE, pdFALSE, pdMS_TO_TICKS(20000));
        if ((bits & (GOT_IP | LOST | BUS_FAILED)) != GOT_IP) { rc = 59; goto cleanup; }
        generation = network_epoch();
        lab_event("station_reconnected", 1);
        rc = network_diagnostic(input + 102, ms + (esp_timer_get_time() - start) / 1000, 0, &retirement);
    }
    if (network_epoch() != generation && rc == 0) rc = 19;
cleanup:
    physical = await_retirement(&retirement);
    if (physical) rc = physical;
    if (retirement) goto retain_network;
    clear_private(input, sizeof(input));
    clear_private(&config, sizeof(config));
    if (uart) uart_driver_delete(UART_NUM_0);
    if (started && esp_wifi_stop() != ESP_OK && rc == 0) rc = 20;
    if (wifi && esp_wifi_deinit() != ESP_OK && rc == 0) rc = 21;
    if (netif) esp_netif_destroy_default_wifi(netif);
    if (hosted && eh_host_deinit() != 0 && rc == 0) rc = 22;
    for (unsigned i = 0; i < 3; i++)
        if (hooks[i]) esp_event_handler_instance_unregister(bases[i], ESP_EVENT_ANY_ID, hooks[i]);
    if (loop) esp_event_loop_delete_default();
    vEventGroupDelete(state);
    vTaskDelay(pdMS_TO_TICKS(100));
    resources(6);
    return rc;
retain_network:
    /* An unacknowledged RPC or broken diagnostic keeps the one-shot station
     * quarantined until reset. Never destroy resources reachable by its worker. */
    if (rc == 60) (void)await_retirement(&retirement);
    clear_private(input, sizeof(input));
    clear_private(&config, sizeof(config));
    if (uart) uart_driver_delete(UART_NUM_0);
    return rc;
}
