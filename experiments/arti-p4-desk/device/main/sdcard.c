/* #103/#104 (LAB ONLY): the microSD slot for Tor's directory slots, and the
 * lab commands that look at, format, measure and seed the card.
 *
 * The slot of the Waveshare ESP32-P4-WIFI6-POE-ETH (schematic): CLK 43,
 * CMD 44, D0..D3 39..42 (SDMMC slot 0, the fixed IOMUX pins), 51 k pull-ups
 * and IO supply from the on-chip LDO channel 4, card VDD from 3V3 through a
 * P-MOSFET that GPIO45 switches off when high (a 10 k pull-down keeps the
 * card on). #103 mounted with the IDF default, which is slot 1 on the P4.
 *
 * Only the mount attempt runs by itself at boot. The card is formatted only
 * by "sdformat". Command results are "SG104" rows. */
#include <errno.h>
#include <stdbool.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include "diskio_impl.h"
#include "diskio_sdmmc.h"
#include "driver/gpio.h"
#include "driver/sdmmc_host.h"
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "esp_vfs_fat.h"
#include "ff.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "sd_pwr_ctrl_by_on_chip_ldo.h"
#include "sdmmc_cmd.h"

extern int tor_dir_read(uint32_t off, void *buf, size_t len);
extern int tor_dir_erase(uint32_t off, size_t len);
extern int tor_dir_write(uint32_t off, const void *buf, size_t len);

#define SD_POWER_OFF_GPIO GPIO_NUM_45
#define MOUNT "/sdcard"

static sdmmc_card_t *s_card;
static sd_pwr_ctrl_handle_t s_pwr;

/* The card is off while GPIO45 is high. */
static void power_cycle(void)
{
    gpio_config_t io = {.pin_bit_mask = 1ULL << SD_POWER_OFF_GPIO, .mode = GPIO_MODE_OUTPUT};
    gpio_config(&io);
    gpio_set_level(SD_POWER_OFF_GPIO, 1);
    vTaskDelay(pdMS_TO_TICKS(200));
    gpio_set_level(SD_POWER_OFF_GPIO, 0);
    vTaskDelay(pdMS_TO_TICKS(100));
}

static esp_err_t power_handle(void)
{
    if (s_pwr) return ESP_OK;
    sd_pwr_ctrl_ldo_config_t ldo = {.ldo_chan_id = 4};
    return sd_pwr_ctrl_new_on_chip_ldo(&ldo, &s_pwr);
}

static sdmmc_host_t host_cfg(int khz)
{
    sdmmc_host_t host = SDMMC_HOST_DEFAULT();
    host.slot = SDMMC_HOST_SLOT_0;
    host.max_freq_khz = khz;
    host.pwr_ctrl_handle = s_pwr;
    return host;
}

static sdmmc_slot_config_t slot_cfg(int width)
{
    sdmmc_slot_config_t slot = SDMMC_SLOT_CONFIG_DEFAULT();
    slot.width = width;
    slot.flags |= SDMMC_SLOT_FLAG_INTERNAL_PULLUP;
    return slot;
}

static void unmount(void)
{
    if (s_card) esp_vfs_fat_sdcard_unmount(MOUNT, s_card);
    s_card = NULL;
}

static esp_err_t mount(int width, int khz)
{
    unmount();
    esp_err_t rc = power_handle();
    if (rc != ESP_OK) return rc;
    sdmmc_host_t host = host_cfg(khz);
    sdmmc_slot_config_t slot = slot_cfg(width);
    esp_vfs_fat_sdmmc_mount_config_t mc = {.format_if_mount_failed = false, .max_files = 4,
                                           .allocation_unit_size = 16 * 1024};
    rc = esp_vfs_fat_sdmmc_mount(MOUNT, &host, &slot, &mc, &s_card);
    if (rc != ESP_OK) s_card = NULL;
    return rc;
}

/* The card alone, without a file system (for a blank or foreign card, and to
 * tell "no card" from "no FAT"). The host is left initialised on success. */
static esp_err_t raw_card(int width, int khz, sdmmc_card_t *card)
{
    unmount();
    esp_err_t rc = power_handle();
    if (rc != ESP_OK) return rc;
    sdmmc_host_t host = host_cfg(khz);
    sdmmc_slot_config_t slot = slot_cfg(width);
    rc = host.init();
    if (rc != ESP_OK) return rc;
    rc = sdmmc_host_init_slot(host.slot, &slot);
    if (rc == ESP_OK) rc = sdmmc_card_init(&host, card);
    if (rc != ESP_OK) host.deinit_p(host.slot);
    return rc;
}

static void raw_done(const sdmmc_card_t *card) { card->host.deinit_p(card->host.slot); }

static const char *card_type(const sdmmc_card_t *c)
{
    if (c->is_mmc) return "MMC";
    if (c->is_sdio) return "SDIO";
    if (!(c->ocr & (1u << 30))) return "SDSC";
    return (uint64_t)c->csd.capacity * c->csd.sector_size > (32ull << 30) ? "SDXC" : "SDHC";
}

static void card_fields(const sdmmc_card_t *c)
{
    printf("\"type\":\"%s\",\"name\":\"%.7s\",\"mfg_id\":%d,\"bytes\":%llu,\"bus_width\":%d,\"khz\":%d,\"max_khz\":%d",
           card_type(c), c->cid.name, c->cid.mfg_id,
           (unsigned long long)c->csd.capacity * c->csd.sector_size, 1 << c->log_bus_width, (int)c->real_freq_khz,
           (int)c->max_freq_khz);
}

static const char *fs_name(int t)
{
    return t == FS_FAT12 ? "FAT12" : t == FS_FAT16 ? "FAT16" : t == FS_FAT32 ? "FAT32" : t == FS_EXFAT ? "exFAT" : "unknown";
}

static void mounted_row(const char *event)
{
    FATFS *fs = NULL;
    DWORD free_clusters = 0;
    char drv[3] = {(char)('0' + ff_diskio_get_pdrv_card(s_card)), ':', 0};
    FRESULT fr = f_getfree(drv, &free_clusters, &fs);
    uint64_t total = 0, avail = 0;
    esp_vfs_fat_info(MOUNT, &total, &avail);
    printf("SG104 {\"event\":\"%s\",\"mounted\":true,", event);
    card_fields(s_card);
    printf(",\"fs\":\"%s\",\"cluster_bytes\":%u,\"fs_bytes\":%llu,\"free_bytes\":%llu}\n",
           fr == FR_OK ? fs_name(fs->fs_type) : "unknown",
           fr == FR_OK ? (unsigned)(fs->csize * s_card->csd.sector_size) : 0u, (unsigned long long)total,
           (unsigned long long)avail);
}

/* One attempt: mount; on failure, say whether a card answers at all. */
static bool attempt(const char *event, int width, int khz)
{
    esp_err_t rc = mount(width, khz);
    if (rc == ESP_OK) {
        mounted_row(event);
        return true;
    }
    sdmmc_card_t card;
    esp_err_t raw = raw_card(width, khz, &card);
    printf("SG104 {\"event\":\"%s\",\"mounted\":false,\"want_width\":%d,\"want_khz\":%d,\"mount_rc\":%d,"
           "\"mount_error\":\"%s\",\"card_rc\":%d,\"card_error\":\"%s\",\"card\":%s",
           event, width, khz, (int)rc, esp_err_to_name(rc), (int)raw, esp_err_to_name(raw), raw == ESP_OK ? "true" : "false");
    if (raw == ESP_OK) {
        printf(",");
        card_fields(&card);
        raw_done(&card);
    }
    printf("}\n");
    return false;
}

/* "sdinfo": the mounted card, or (after a power cycle) 4 bit at 20 MHz, then
 * once 1 bit at the probing frequency. */
void sd_info(void)
{
    if (s_card) {
        mounted_row("sdinfo");
        return;
    }
    power_cycle();
    if (!attempt("sdinfo", 4, SDMMC_FREQ_DEFAULT)) attempt("sdinfo_1bit", 1, SDMMC_FREQ_PROBING);
}

/* "sdformat": one FAT32 partition over the whole card, then mount.
 * #122: "sdformat16": FAT16 with 16 KiB clusters instead (FatFs moves at most
 * one cluster per card command; this card's FAT32 needs 1 KiB clusters). */
static int s_format_fat16 = 0;
void sd_format(void);
void sd_format16(void)
{
    s_format_fat16 = 1;
    sd_format();
    s_format_fat16 = 0;
}

void sd_format(void)
{
    sdmmc_card_t card;
    esp_err_t rc = raw_card(4, SDMMC_FREQ_DEFAULT, &card);
    FRESULT fr = FR_NOT_READY;
    uint32_t au = 0;
    int64_t t0 = esp_timer_get_time();
    if (rc == ESP_OK) {
        BYTE pdrv = 0xff;
        const size_t work = 16 * 1024;
        void *buf = heap_caps_malloc(work, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
        if (buf && ff_diskio_get_drive(&pdrv) == ESP_OK) {
            /* 0: FatFs picks by the volume size and halves until the volume has
             * the 65525 clusters FAT32 needs (a 120 MB card needs 1 KiB). */
            au = s_format_fat16 ? 16 * 1024 : 0;
            ff_diskio_register_sdmmc(pdrv, &card);
            char drv[3] = {(char)('0' + pdrv), ':', 0};
            LBA_t plist[] = {100, 0, 0, 0};
            fr = f_fdisk(pdrv, plist, buf);
            if (fr == FR_OK) {
                MKFS_PARM opt = {.fmt = s_format_fat16 ? FM_FAT : FM_FAT32, .au_size = au};
                fr = f_mkfs(drv, &opt, buf, work);
            }
            ff_diskio_unregister(pdrv);
        }
        free(buf);
        raw_done(&card);
    }
    printf("SG104 {\"event\":\"sdformat\",\"card_rc\":%d,\"fatfs_rc\":%d,\"au_asked\":%u,\"ms\":%lld}\n", (int)rc,
           (int)fr, (unsigned)au, (long long)((esp_timer_get_time() - t0) / 1000));
    if (rc == ESP_OK && fr == FR_OK) attempt("sdformat_mount", 4, SDMMC_FREQ_DEFAULT);
}

static uint32_t pattern(size_t offset) { return (uint32_t)offset * 2654435761u; }

/* "sdspeed": 4 MiB in 32 KiB blocks, written (with fsync), read back and
 * compared; the test file is deleted. */
void sd_speed(void)
{
    const size_t block = 32 * 1024, blocks = 128;
    uint8_t *buf = heap_caps_aligned_alloc(64, block, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    bool ok = buf && s_card;
    int64_t write_us = 0, read_us = 0;
    size_t bad = 0;
    FILE *f = ok ? fopen(MOUNT "/speed.tmp", "wb") : NULL;
    ok = ok && f;
    if (f) {
        setvbuf(f, NULL, _IONBF, 0);
        for (size_t i = 0; i < blocks && ok; i++) {
            for (size_t k = 0; k < block; k += 4) *(uint32_t *)(buf + k) = pattern(i * block + k);
            int64_t t0 = esp_timer_get_time();
            ok = fwrite(buf, 1, block, f) == block;
            write_us += esp_timer_get_time() - t0;
        }
        int64_t t0 = esp_timer_get_time();
        ok = ok && fsync(fileno(f)) == 0;
        ok = (fclose(f) == 0) && ok;
        write_us += esp_timer_get_time() - t0;
        f = ok ? fopen(MOUNT "/speed.tmp", "rb") : NULL;
        ok = ok && f;
    }
    if (ok) {
        setvbuf(f, NULL, _IONBF, 0);
        for (size_t i = 0; i < blocks && ok; i++) {
            int64_t t0 = esp_timer_get_time();
            ok = fread(buf, 1, block, f) == block;
            read_us += esp_timer_get_time() - t0;
            for (size_t k = 0; k < block && ok; k += 4)
                if (*(uint32_t *)(buf + k) != pattern(i * block + k)) bad++;
        }
        fclose(f);
    }
    bool deleted = s_card && unlink(MOUNT "/speed.tmp") == 0;
    free(buf);
    printf("SG104 {\"event\":\"sdspeed\",\"ok\":%s,\"bytes\":%u,\"block\":%u,\"write_ms\":%lld,\"read_ms\":%lld,"
           "\"bad_words\":%u,\"deleted\":%s}\n",
           ok && !bad ? "true" : "false", (unsigned)(block * blocks), (unsigned)block, (long long)(write_us / 1000),
           (long long)(read_us / 1000), (unsigned)bad, deleted ? "true" : "false");
}

static void file_row(const char *path, int slot)
{
    struct stat st;
    long long size = stat(path, &st) == 0 ? (long long)st.st_size : -1;
    char magic[9] = {0};
    FILE *f = fopen(path, "rb");
    if (f) {
        if (fread(magic, 1, 8, f) != 8 || strncmp(magic, "SGTDIR", 6) != 0) magic[0] = 0;
        fclose(f);
    }
    printf("SG104 {\"event\":\"sdslot\",\"slot\":%d,\"size\":%lld,\"magic\":\"%s\"}\n", slot, size, magic);
}

/* "sdls": the two slot files (size and format magic only). */
void sd_slots(void)
{
    file_row(MOUNT "/tor/slot0.bin", 0);
    file_row(MOUNT "/tor/slot1.bin", 1);
}

/* "sdseed": copy the two directory slots of the tor_dir partition into the
 * slot files, so the next start from the card is a warm start. */
void sd_seed(void)
{
    const size_t chunk = 32 * 1024, slot_len = 8 * 1024 * 1024;
    uint8_t *buf = heap_caps_aligned_alloc(64, chunk, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    bool ready = buf && s_card && (mkdir(MOUNT "/tor", 0777) == 0 || errno == EEXIST);
    for (int i = 0; i < 2 && ready; i++) {
        const char *path = i ? MOUNT "/tor/slot1.bin" : MOUNT "/tor/slot0.bin";
        int64_t t0 = esp_timer_get_time();
        size_t used = 0;
        bool ok = true;
        /* Up to the slot's last chunk that holds anything but erased flash. */
        for (size_t off = 0; off < slot_len && ok; off += chunk) {
            ok = tor_dir_read(i * slot_len + off, buf, chunk) == 0;
            for (size_t k = 0; k < chunk && ok; k++)
                if (buf[k] != 0xff) {
                    used = off + chunk;
                    break;
                }
        }
        FILE *f = ok && used ? fopen(path, "wb") : NULL;
        ok = ok && (!used || f);
        for (size_t off = 0; f && off < used && ok; off += chunk)
            ok = tor_dir_read(i * slot_len + off, buf, chunk) == 0 && fwrite(buf, 1, chunk, f) == chunk;
        if (f) {
            ok = ok && fflush(f) == 0 && fsync(fileno(f)) == 0;
            ok = (fclose(f) == 0) && ok;
        }
        printf("SG104 {\"event\":\"sdseed\",\"slot\":%d,\"ok\":%s,\"copied\":%u,\"ms\":%lld}\n", i, ok ? "true" : "false",
               (unsigned)used, (long long)((esp_timer_get_time() - t0) / 1000));
    }
    if (!ready) printf("SG104 {\"event\":\"sdseed\",\"ok\":false}\n");
    free(buf);
    sd_slots();
}

/* #114 (LAB ONLY) "sdtodir": the reverse of "sdseed": copy the card's two
 * slot files into the tor_dir partition's slots (each erased first up to the
 * larger of its old content and the file), so that a later "sdseed" puts this
 * directory back on the card: an older stored directory for a start, made on
 * the board itself. Directory store only (never tor_state or NVS). */
void sd_todir(void)
{
    const size_t chunk = 32 * 1024, slot_len = 8 * 1024 * 1024;
    uint8_t *buf = heap_caps_aligned_alloc(64, chunk, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    bool ready = buf && s_card;
    for (int i = 0; i < 2 && ready; i++) {
        const char *path = i ? MOUNT "/tor/slot1.bin" : MOUNT "/tor/slot0.bin";
        int64_t t0 = esp_timer_get_time();
        size_t old = 0, len = 0;
        bool ok = true;
        for (size_t off = 0; off < slot_len && ok; off += chunk) {
            ok = tor_dir_read(i * slot_len + off, buf, chunk) == 0;
            for (size_t k = 0; k < chunk && ok; k++)
                if (buf[k] != 0xff) {
                    old = off + chunk;
                    break;
                }
        }
        struct stat st;
        if (stat(path, &st) == 0 && st.st_size > 0) len = (size_t)st.st_size;
        ok = ok && len <= slot_len;
        size_t erase = (old > len ? old : len);
        erase = (erase + 65535u) & ~(size_t)65535u;
        if (erase > slot_len) erase = slot_len;
        if (ok && erase) ok = tor_dir_erase(i * slot_len, erase) == 0;
        FILE *f = ok && len ? fopen(path, "rb") : NULL;
        ok = ok && (!len || f);
        for (size_t off = 0; f && off < len && ok; off += chunk) {
            size_t n = len - off < chunk ? len - off : chunk;
            ok = fread(buf, 1, n, f) == n && tor_dir_write(i * slot_len + off, buf, n) == 0;
        }
        if (f) fclose(f);
        printf("SG114 {\"event\":\"sdtodir\",\"slot\":%d,\"ok\":%s,\"copied\":%u,\"erased\":%u,\"ms\":%lld}\n", i,
               ok ? "true" : "false", (unsigned)len, (unsigned)erase, (long long)((esp_timer_get_time() - t0) / 1000));
    }
    if (!ready) printf("SG114 {\"event\":\"sdtodir\",\"ok\":false}\n");
    free(buf);
}

/* #175 (LAB ONLY) "sdkeep N" (0 or 1): copy the stored directory (both slots and their
 * compact files) to /tor/keepN; "sdback N": put that copy back, so that a start finds
 * the same older directory again. Tor must be stopped. Directory store only. */
void sd_keep(int place, bool back)
{
    static const char *const name[4] = { "slot0.bin", "slot1.bin", "compact0.bin", "compact1.bin" };
    const size_t chunk = 32 * 1024;
    uint8_t *buf = heap_caps_aligned_alloc(64, chunk, MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    bool ok = buf && s_card && (mkdir(place ? MOUNT "/tor/keep1" : MOUNT "/tor/keep0", 0777) == 0 || errno == EEXIST);
    unsigned files = 0, bytes = 0;
    int64_t t0 = esp_timer_get_time();
    for (int i = 0; i < 4 && ok; i++) {
        char live[40], kept[40];
        snprintf(live, sizeof live, MOUNT "/tor/%s", name[i]);
        snprintf(kept, sizeof kept, MOUNT "/tor/keep%d/%s", place ? 1 : 0, name[i]);
        const char *from = back ? kept : live, *to = back ? live : kept;
        struct stat st;
        if (stat(from, &st) != 0) { remove(to); continue; }   /* no such file then: none now */
        FILE *in = fopen(from, "rb"), *out = in ? fopen(to, "wb") : NULL;
        ok = in && out;
        size_t left = (size_t)st.st_size;
        while (ok && left) {
            size_t n = left < chunk ? left : chunk;
            ok = fread(buf, 1, n, in) == n && fwrite(buf, 1, n, out) == n;
            left -= n;
            bytes += n;
        }
        if (out) { ok = ok && fflush(out) == 0 && fsync(fileno(out)) == 0; ok = fclose(out) == 0 && ok; }
        if (in) fclose(in);
        files += ok;
    }
    free(buf);
    printf("SG175 {\"event\":\"%s\",\"place\":%d,\"ok\":%s,\"files\":%u,\"bytes\":%u,\"ms\":%lld}\n", back ? "sdback" : "sdkeep", place, ok ? "true" : "false",
           files, bytes, (long long)((esp_timer_get_time() - t0) / 1000));
}

bool sd_mounted(void) { return s_card != NULL; }

/* The attempt at boot (#103). 0: mounted; else the ESP-IDF error code. */
int sd_mount(void)
{
    esp_err_t rc = mount(4, SDMMC_FREQ_DEFAULT);
    uint64_t mb = s_card ? (uint64_t)s_card->csd.capacity * s_card->csd.sector_size / (1024 * 1024) : 0;
    printf("SG103 {\"event\":\"sd\",\"mounted\":%s,\"rc\":%d,\"size_mb\":%llu}\n", rc == ESP_OK ? "true" : "false",
           (int)rc, (unsigned long long)mb);
    return rc == ESP_OK ? 0 : (int)rc;
}
