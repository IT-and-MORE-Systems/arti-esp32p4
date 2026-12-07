#include "entropy.h"
#include "bootloader_random.h"
#include "esp_system.h"
#include "esp_rom_sys.h"
#include "sdkconfig.h"
#include "esp_attr.h"
#include <string.h>
#if CONFIG_ESP_BRINGUP_BYPASS_RANDOM_SETTING || !CONFIG_ESP32P4_SELECTS_REV_LESS_V3
#error Unexpected silicon or bring-up random source
#endif

extern void __real_esp_fill_random(void *, size_t);
void __wrap_esp_fill_random(void *out, size_t length)
{
    platform_entropy_fill(out, length);
}

void platform_source_enable(void) { bootloader_random_enable(); }

#ifdef PLATFORM_FAULT_PROBE
/* Only this injected image holds the expected silent panic reboot for capture. */
RTC_NOINIT_ATTR static uint32_t failed_probe;
bool platform_fault_held(void) {
    return esp_reset_reason() == ESP_RST_PANIC && failed_probe == 0x48464c54u;
}
static bool inject;
void platform_arm_stuck_source(void) { inject = true; }
#endif

bool platform_source_read(uint8_t *out, size_t length)
{
#ifdef PLATFORM_FAULT_PROBE
    if (inject) {
        memset(out, 0, length);
        return true;
    }
#endif
    __real_esp_fill_random(out, length);
    return true;
}

_Noreturn void platform_source_fatal(void)
{
#ifdef PLATFORM_FAULT_PROBE
    failed_probe = 0x48464c54u;
#endif
    esp_rom_printf("SG48 ENTROPY_FATAL\n");
    esp_system_abort("platform entropy fatal");
}
