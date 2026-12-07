#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_memory_utils.h"
#include "esp_partition.h"
#include "esp_random.h"
#include "nvs.h"
#include "nvs_flash.h"

// Only the single tor-persist registry mounts this partition. All calls on a live
// mount are serialized by its namespace mutex. No handle escapes to other clients.
static nvs_handle_t handle;
static bool mounted;
extern void lab_phase(unsigned, unsigned);
static unsigned sets;
static unsigned external_sets;

esp_err_t state_mount(bool provision)
{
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

esp_err_t state_get(uint8_t *out, size_t *len) { return nvs_get_blob(handle, "snapshot", out, len); }
esp_err_t state_set(const uint8_t *bytes, size_t len)
{
    ++sets;
    if (esp_ptr_external_ram(bytes)) ++external_sets;
    if (sets == 7 || sets == 19) lab_phase(33, sets);
    return nvs_set_blob(handle, "snapshot", bytes, len);
}
esp_err_t state_commit(void) { return nvs_commit(handle); }

bool state_writer_image(void) { return STATE_PROVISION_IMAGE; }
unsigned state_set_calls(void) { return sets; }
unsigned state_external_sets(void) { return external_sets; }
esp_err_t state_stats(size_t *used, size_t *free_entries)
{
    nvs_stats_t stats;
    esp_err_t err = nvs_get_stats("tor_state", &stats);
    if (err == ESP_OK) { *used = stats.used_entries; *free_entries = stats.free_entries; }
    return err;
}
uint32_t state_nonce(void) { return esp_random(); }
