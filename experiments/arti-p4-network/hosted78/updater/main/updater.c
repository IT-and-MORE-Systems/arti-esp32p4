/* #078: update the ESP32-C6 co-processor to esp_hosted 3.1.0 over SDIO.
 *
 * Flow after esp-hosted-mcu v3.1.0 examples/ota/coprocessor_ota/mcu_host and
 * SimpleGo platform/p4_c6_update.c (read only): check the embedded image
 * (ESP32-C6 chip id, appended SHA-256) before the C6 is touched, then
 * OTA begin, write in EH_HOST_CP_OTA_CHUNK_MAX chunks, end. A C6 that reports
 * no version, or one older than 2.6, gets no activate call. Then the P4
 * restarts and reads the C6 version again. At most two attempts, counted in
 * RTC memory that survives the software restart. Every result is an SG27
 * integer event; the image never writes P4 flash or NVS. */
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include "esp_app_desc.h"
#include "esp_app_format.h"
#include "esp_attr.h"
#include "esp_event.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "psa/crypto.h"
#include "nvs.h"
#include "nvs_flash.h"
#include "eh_host_core.h"
#include "eh_host_cp_ota.h"
#include "eh_host_sys.h"

extern const uint8_t c6_start[] asm("_binary_c6_image_bin_start");
extern const uint8_t c6_end[] asm("_binary_c6_image_bin_end");
extern uint32_t eh_host_mcu_transport_get_fw_version(void);
extern uint8_t eh_host_mcu_transport_get_chip_id(void);
extern void h78_emit(unsigned);

#define MAGIC 0x07800078u
#define MAX_ATTEMPTS 2
RTC_NOINIT_ATTR static uint32_t attempts_magic;
RTC_NOINIT_ATTR static uint32_t attempts;
static unsigned storage_calls;

void lab_event(const char *event, int64_t value)
{
    printf("SG27 {\"event\":\"%s\",\"value\":%" PRId64 "}\n", event, value);
}

/* Refused and counted, as in the probe images. */
esp_err_t __wrap_nvs_flash_init_partition(const char *p) { (void)p; storage_calls++; return ESP_ERR_NOT_ALLOWED; }
esp_err_t __wrap_nvs_open_from_partition(const char *p, const char *n, nvs_open_mode_t m, nvs_handle_t *h)
{ (void)p; (void)n; (void)m; (void)h; storage_calls++; return ESP_ERR_NOT_ALLOWED; }
esp_err_t __wrap_nvs_set_blob(nvs_handle_t h, const char *k, const void *v, size_t l)
{ (void)h; (void)k; (void)v; (void)l; storage_calls++; return ESP_ERR_NOT_ALLOWED; }
esp_err_t __wrap_nvs_commit(nvs_handle_t h) { (void)h; storage_calls++; return ESP_ERR_NOT_ALLOWED; }

/* Size of the complete ESP32-C6 application image, or a negative code. */
static int64_t check_image(void)
{
    size_t total = (size_t)(c6_end - c6_start);
    esp_image_header_t h;
    if (total < sizeof(h)) return -1;
    memcpy(&h, c6_start, sizeof(h));
    if (h.magic != ESP_IMAGE_HEADER_MAGIC) return -2;
    if (h.chip_id != ESP_CHIP_ID_ESP32C6 || h.hash_appended != 1) return -3;
    size_t off = sizeof(h);
    for (int i = 0; i < h.segment_count; i++) {
        esp_image_segment_header_t s;
        if (off + sizeof(s) > total) return -4;
        memcpy(&s, c6_start + off, sizeof(s));
        if (i == 0) {
            esp_app_desc_t d;
            if (off + sizeof(s) + sizeof(d) > total) return -4;
            memcpy(&d, c6_start + off + sizeof(s), sizeof(d));
            if (d.magic_word != ESP_APP_DESC_MAGIC_WORD) return -5;
        }
        off += sizeof(s) + s.data_len;
    }
    off = (off | 15) + 1 + 32;          /* checksum block, then the SHA-256 */
    if (off != total) return -6;
    uint8_t got[32];
    size_t got_len = 0;
    if (psa_crypto_init() != PSA_SUCCESS ||
        psa_hash_compute(PSA_ALG_SHA_256, c6_start, off - 32, got, sizeof(got), &got_len) != PSA_SUCCESS ||
        got_len != sizeof(got)) return -7;
    if (memcmp(got, c6_start + off - 32, sizeof(got)) != 0) return -8;
    return (int64_t)off;
}

static void finish(int64_t result)
{
    lab_event("u_storage_calls", storage_calls);
    printf("SG27 {\"event\":\"result\",\"status\":\"%s\",\"rc\":%" PRId64 ",\"alloc_fail\":0}\n",
           result == 0 ? "PASS" : "FAIL", result);
    for (;;) vTaskDelay(pdMS_TO_TICKS(1000));
}

void app_main(void)
{
    char elf[65] = {0};
    esp_app_get_elf_sha256(elf, sizeof(elf));
    printf("SG27 {\"event\":\"boot\",\"experiment\":\"078u\",\"elf_sha256\":\"%s\"}\n", elf);
    if (attempts_magic != MAGIC) {
        attempts_magic = MAGIC;
        attempts = 0;
    }
    lab_event("u_attempts_before", attempts);
    int64_t size = check_image();
    lab_event("u_image", size);
    if (size < 0) finish(1);

    if (esp_event_loop_create_default() != ESP_OK) finish(2);
    if (eh_host_init(NULL) != 0) finish(3);
    if (eh_host_connect_to_slave() != 0) finish(4);
    lab_event("u_cp_chip", eh_host_mcu_transport_get_chip_id());
    lab_event("u_cp_boot_version", eh_host_mcu_transport_get_fw_version());
    eh_host_coprocessor_fwver_t v = {0};
    esp_err_t version_rc = eh_host_sys_get_cp_fw_version(&v);
    lab_event("u_cp_version_rc", version_rc);
    lab_event("u_cp_major", v.major1);
    lab_event("u_cp_minor", v.minor1);
    lab_event("u_cp_patch", v.patch1);
    h78_emit(0);
    if (version_rc == ESP_OK && v.major1 == 3 && v.minor1 == 1 && v.patch1 == 0) {
        lab_event("u_cp_current", 1);
        finish(0);
    }
    if (attempts >= MAX_ATTEMPTS) {
        lab_event("u_exhausted", attempts);
        finish(5);
    }
    attempts++;
    lab_event("u_attempt", attempts);

    int64_t t0 = esp_timer_get_time();
    esp_err_t err = eh_host_cp_ota_begin();
    lab_event("u_ota_begin", err);
    if (err != ESP_OK) finish(6);
    lab_event("u_chunk", EH_HOST_CP_OTA_CHUNK_MAX);
    for (int64_t off = 0; off < size; off += EH_HOST_CP_OTA_CHUNK_MAX) {
        uint32_t n = size - off < EH_HOST_CP_OTA_CHUNK_MAX ? (uint32_t)(size - off) : EH_HOST_CP_OTA_CHUNK_MAX;
        err = eh_host_cp_ota_write(c6_start + off, n);
        if (err != ESP_OK) {
            lab_event("u_ota_write_at", off);
            lab_event("u_ota_write", err);
            lab_event("u_ota_end_after_error", eh_host_cp_ota_end());
            finish(7);
        }
    }
    lab_event("u_ota_written", size);
    err = eh_host_cp_ota_end();
    lab_event("u_ota_end", err);
    lab_event("u_ota_ms", (esp_timer_get_time() - t0) / 1000);
    if (err != ESP_OK) finish(8);
    /* No version, or older than 2.6: the C6 has no activate call and boots
     * the new image on its own. */
    bool newer = version_rc == ESP_OK && (v.major1 > 2 || (v.major1 == 2 && v.minor1 > 5));
    if (newer) lab_event("u_ota_activate", eh_host_cp_ota_activate());
    else lab_event("u_activate_skipped", 1);
    h78_emit(3);
    lab_event("u_restart", 1);
    eh_host_deinit();
    vTaskDelay(pdMS_TO_TICKS(2000));
    esp_restart();
}
