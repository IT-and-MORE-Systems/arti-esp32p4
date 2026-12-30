/* #179 NVS host test: from tests/host of IT-and-MORE-Systems/simplego-phone, main f2495d9c. */
#pragma once
#include "esp_err.h"
#ifdef __cplusplus
extern "C" {
#endif
typedef int esp_partition_type_t, esp_partition_subtype_t;
#define ESP_PARTITION_TYPE_DATA 1
#define ESP_PARTITION_SUBTYPE_ANY 0xff
#define ESP_PARTITION_SUBTYPE_DATA_NVS 2
typedef struct {
    esp_partition_type_t type;
    esp_partition_subtype_t subtype;
    uint32_t address, size, erase_size;
    char label[17];
    bool encrypted, readonly;
} esp_partition_t;
const esp_partition_t *esp_partition_find_first(esp_partition_type_t t, esp_partition_subtype_t s, const char *label);
esp_err_t esp_partition_read(const esp_partition_t *p, size_t off, void *dst, size_t n);
esp_err_t esp_partition_read_raw(const esp_partition_t *p, size_t off, void *dst, size_t n);
esp_err_t esp_partition_write(const esp_partition_t *p, size_t off, const void *src, size_t n);
esp_err_t esp_partition_write_raw(const esp_partition_t *p, size_t off, const void *src, size_t n);
esp_err_t esp_partition_erase_range(const esp_partition_t *p, size_t off, size_t n);
#ifdef __cplusplus
}
#endif

/* ESP-IDF 5.5.6 asks this. */
static inline uint32_t esp_partition_get_main_flash_sector_size(void) { return 4096; }
