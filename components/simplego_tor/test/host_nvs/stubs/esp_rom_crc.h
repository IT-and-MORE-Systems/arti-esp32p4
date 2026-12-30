/* #179 NVS host test: from tests/host of IT-and-MORE-Systems/simplego-phone, main f2495d9c. */
#pragma once
#include <stdint.h>
#ifdef __cplusplus
extern "C"
#endif
uint32_t esp_rom_crc32_le(uint32_t crc, uint8_t const *buf, uint32_t len);
