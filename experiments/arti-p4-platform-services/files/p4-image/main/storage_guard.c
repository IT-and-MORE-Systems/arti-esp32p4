#include "nvs.h"
#include "nvs_flash.h"
#include <stdatomic.h>

/* This probe has no storage owner. Deny attempted mounts and writes upstream of NVS. */
static atomic_uint calls;
unsigned platform_storage_calls(void) { return atomic_load(&calls); }
static esp_err_t denied(void) { atomic_fetch_add(&calls, 1); return ESP_ERR_NOT_SUPPORTED; }
esp_err_t __wrap_nvs_set_blob(nvs_handle_t h, const char *k, const void *v, size_t n) { return denied(); }
esp_err_t __wrap_nvs_commit(nvs_handle_t h) { return denied(); }
esp_err_t __wrap_nvs_flash_init_partition(const char *p) { return denied(); }
esp_err_t __wrap_nvs_open_from_partition(const char *p, const char *n, nvs_open_mode_t m, nvs_handle_t *h) { return denied(); }
