#pragma once
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

void platform_entropy_init(void);
bool platform_entropy_ready(void);
void platform_entropy_fill(void *out, size_t length);
unsigned platform_entropy_calls(void);

/* Private, statically linked callbacks. Their lifetime is the entire boot. */
void platform_source_enable(void);
bool platform_source_read(uint8_t *out, size_t length);
_Noreturn void platform_source_fatal(void);
