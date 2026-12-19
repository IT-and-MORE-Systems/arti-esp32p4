#pragma once
#include <stdint.h>
/* #141 host: a clock the test moves (host_time_us). */
__attribute__((weak)) int64_t host_time_us;
static inline int64_t esp_timer_get_time(void) { return host_time_us; }
