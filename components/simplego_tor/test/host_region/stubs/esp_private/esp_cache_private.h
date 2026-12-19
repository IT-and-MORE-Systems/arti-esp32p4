#pragma once
/* #137 host: ESP32-P4's PSRAM cache line (CONFIG_CACHE_L2_CACHE_LINE_SIZE 128 on the desk image). */
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"
static inline esp_err_t esp_cache_get_alignment(uint32_t heap_caps, size_t *out) { (void)heap_caps; *out = 128; return ESP_OK; }
