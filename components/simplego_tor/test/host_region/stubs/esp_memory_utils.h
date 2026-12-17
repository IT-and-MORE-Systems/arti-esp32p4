#pragma once
#include <stdbool.h>
#include <stdint.h>
/* Host: no IRAM aliases; "external RAM" is the harness's fake PSRAM. */
extern uintptr_t host_psram_lo, host_psram_hi;
static inline bool esp_ptr_external_ram(const void *p) { uintptr_t a = (uintptr_t)p; return a >= host_psram_lo && a < host_psram_hi; }
static inline bool esp_ptr_in_diram_iram(const void *p) { (void)p; return false; }
static inline bool esp_ptr_in_diram_dram(const void *p) { (void)p; return false; }
static inline bool esp_ptr_in_rtc_iram_fast(const void *p) { (void)p; return false; }
static inline bool esp_ptr_in_rtc_dram_fast(const void *p) { (void)p; return false; }
static inline bool esp_dram_match_iram(void) { return true; }
static inline bool esp_rtc_dram_match_rtc_iram(void) { return true; }
static inline void *esp_ptr_diram_dram_to_iram(const void *p) { return (void *)p; }
static inline void *esp_ptr_rtc_dram_to_iram(const void *p) { return (void *)p; }
