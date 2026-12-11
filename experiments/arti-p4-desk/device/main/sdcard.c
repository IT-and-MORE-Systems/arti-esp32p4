/* #103 (LAB ONLY): the microSD slot for Tor's directory slots.
 *
 * Slot 0 of the SDMMC host on the P4's fixed pins (CLK 43, CMD 44, D0..D3
 * 39..42), powered by the on-chip LDO channel 4, as ESP-IDF's sd_card example
 * does for the P4. The card is mounted read/write at /sdcard (FAT, never
 * formatted here). One row says whether a card is there; nothing else is
 * read or written by this file. */
#include <stdbool.h>
#include <stdio.h>
#include "driver/sdmmc_host.h"
#include "esp_vfs_fat.h"
#include "sd_pwr_ctrl_by_on_chip_ldo.h"
#include "sdmmc_cmd.h"

static sdmmc_card_t *s_card;

/* 0: mounted; else the ESP-IDF error code (no card, no FAT, no power). */
int sd_mount(void)
{
    sd_pwr_ctrl_ldo_config_t ldo = {.ldo_chan_id = 4};
    sd_pwr_ctrl_handle_t pwr = NULL;
    esp_err_t rc = sd_pwr_ctrl_new_on_chip_ldo(&ldo, &pwr);
    if (rc == ESP_OK) {
        sdmmc_host_t host = SDMMC_HOST_DEFAULT();
        host.pwr_ctrl_handle = pwr;
        sdmmc_slot_config_t slot = SDMMC_SLOT_CONFIG_DEFAULT();
        slot.width = 4;
        slot.flags |= SDMMC_SLOT_FLAG_INTERNAL_PULLUP;
        esp_vfs_fat_sdmmc_mount_config_t mc = {.format_if_mount_failed = false, .max_files = 4,
                                               .allocation_unit_size = 16 * 1024};
        rc = esp_vfs_fat_sdmmc_mount("/sdcard", &host, &slot, &mc, &s_card);
        if (rc != ESP_OK) sd_pwr_ctrl_del_on_chip_ldo(pwr);
    }
    uint64_t mb = s_card ? (uint64_t)s_card->csd.capacity * s_card->csd.sector_size / (1024 * 1024) : 0;
    printf("SG103 {\"event\":\"sd\",\"mounted\":%s,\"rc\":%d,\"size_mb\":%llu}\n", rc == ESP_OK ? "true" : "false",
           (int)rc, (unsigned long long)mb);
    return rc == ESP_OK ? 0 : (int)rc;
}
