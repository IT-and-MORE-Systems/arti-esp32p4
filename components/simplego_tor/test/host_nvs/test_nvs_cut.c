/* #179: the power goes while ESP-IDF's own NVS (its sources as they are) replaces a blob of the size of Tor's Guard state, in a partition
 * of the size of tor_state: at every write and erase of the flash, before it, half of it, and after it. After the next start the blob must
 * be the old or the new one. Made-up data only.
 *
 *   test_nvs_cut [-v]        exit 0: never lost
 *
 * The way of cutting follows tests/host/test_nvs_cut.c of IT-and-MORE-Systems/simplego-phone (main f2495d9c).
 * SPDX-License-Identifier: AGPL-3.0 */
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "esp_partition.h"
#include "nvs.h"
#include "nvs_flash.h"

uint32_t esp_rom_crc32_le(uint32_t crc, const uint8_t *b, uint32_t n)
{
    crc = ~crc;
    while (n--) {
        crc ^= *b++;
        for (int k = 0; k < 8; k++) crc = crc >> 1 ^ (crc & 1 ? 0xedb88320u : 0);
    }
    return ~crc;
}

#define SIZE   (256 * 1024)     /* tor_state */
#define BLOB   22969            /* a "state" write of the board */
#define SAVES  60               /* about five times round the partition */
static uint8_t s_flash[SIZE];
static const esp_partition_t P = { .type = 1, .subtype = 2, .size = SIZE, .erase_size = 4096, .label = "nvs" };
static long s_op, s_cut = -1;
static int s_how;               /* 0: nothing of it, 1: half, 2: all, and nothing after it */
static bool s_off;

const esp_partition_t *esp_partition_find_first(esp_partition_type_t t, esp_partition_subtype_t s, const char *l)
{
    (void)t; (void)s;
    return l && !strcmp(l, "nvs") ? &P : NULL;
}
esp_err_t esp_partition_read(const esp_partition_t *p, size_t o, void *d, size_t n)
{
    if (o + n > p->size) return ESP_ERR_INVALID_SIZE;
    memcpy(d, s_flash + o, n);
    return ESP_OK;
}
esp_err_t esp_partition_read_raw(const esp_partition_t *p, size_t o, void *d, size_t n) { return esp_partition_read(p, o, d, n); }

/* how much of this operation reaches the flash */
static size_t goes(size_t n)
{
    if (s_off) return 0;
    if (s_op++ != s_cut) return n;
    s_off = true;
    return s_how == 0 ? 0 : s_how == 1 ? n / 2 : n;
}
esp_err_t esp_partition_write(const esp_partition_t *p, size_t o, const void *s, size_t n)
{
    if (o + n > p->size) return ESP_ERR_INVALID_SIZE;
    n = goes(n);
    for (size_t i = 0; i < n; i++) s_flash[o + i] &= ((const uint8_t *)s)[i];
    return ESP_OK;
}
esp_err_t esp_partition_write_raw(const esp_partition_t *p, size_t o, const void *s, size_t n) { return esp_partition_write(p, o, s, n); }
esp_err_t esp_partition_erase_range(const esp_partition_t *p, size_t o, size_t n)
{
    if (o + n > p->size) return ESP_ERR_INVALID_SIZE;
    memset(s_flash + o, 0xff, goes(n));
    return ESP_OK;
}

static uint8_t s_b[BLOB], s_r[BLOB + 1], s_keep[SIZE];
static nvs_handle_t s_h;

static void value(int v) { for (int i = 0; i < BLOB; i++) s_b[i] = (uint8_t)(v * 7 + i * 13 + (i >> 8)); }
static bool up(void)
{
    nvs_flash_deinit();
    return nvs_flash_init() == ESP_OK && nvs_open("arti", NVS_READWRITE, &s_h) == ESP_OK;
}
static void down(void) { nvs_close(s_h); }
static bool save(int v)
{
    value(v);
    return nvs_set_blob(s_h, "snapshot", s_b, BLOB) == ESP_OK && nvs_commit(s_h) == ESP_OK;
}
/* the version read back; -1: none; -2: something else */
static int which(int v)
{
    size_t n = sizeof(s_r);
    if (nvs_get_blob(s_h, "snapshot", s_r, &n) != ESP_OK) return -1;
    if (n != BLOB) return -2;
    for (int i = 0; i < 2 && v - i >= 0; i++) {
        value(v - i);
        if (memcmp(s_b, s_r, n) == 0) return v - i;
    }
    return -2;
}

int main(int argc, char **argv)
{
    bool verbose = argc > 1 && !strcmp(argv[1], "-v");
    static const char *const HOW[] = { "before", "half of", "after" };
    long cuts = 0, gone = 0, other = 0, noinit = 0, later = 0, unsaved = 0;
    memset(s_flash, 0xff, SIZE);
    if (!up() || !save(0)) { printf("FAIL the NVS does not start\n"); return 1; }
    down();
    for (int v = 1; v <= SAVES; v++) {
        memcpy(s_keep, s_flash, SIZE);
        long ops = 0;
        for (long c = -1; c < ops; c++) for (int how = 0; how < (c < 0 ? 1 : 3); how++) {
            memcpy(s_flash, s_keep, SIZE);
            s_cut = -1; s_off = false;
            if (!up()) { noinit++; continue; }
            s_op = 0; s_cut = c; s_how = how;
            bool ok = save(v);
            if (c < 0) { ops = s_op; if (!ok) unsaved++; }
            down();
            s_cut = -1; s_off = false;
            if (c < 0) continue;
            cuts++;
            if (!up()) { noinit++; if (verbose) printf("save %d, %s write %ld of %ld: no start\n", v, HOW[how], c, ops); continue; }
            int w = which(v);
            if (w == -1) gone++;
            if (w == -2) other++;
            if (w < 0 && verbose) printf("save %d, %s write %ld of %ld: the state is %s\n", v, HOW[how], c, ops, w == -1 ? "gone" : "something else");
            if (!save(v + 1) || which(v + 1) != v + 1) later++;      /* and the next save works */
            down();
        }
        memcpy(s_flash, s_keep, SIZE);
        if (!up() || !save(v)) { unsaved++; break; }
        down();
    }
    int bad = 0;
#define CHECK(c, ...) do { bool c_ = (c); bad += !c_; printf("%s ", c_ ? "ok  " : "FAIL"); printf(__VA_ARGS__); printf("\n"); } while (0)
    CHECK(cuts > 3000 && unsaved == 0, "%ld cuts in %d replacements of a blob of %d B", cuts, SAVES, BLOB);
    CHECK(noinit == 0, "the NVS starts after every one (%ld do not)", noinit);
    CHECK(gone == 0, "the state is never gone (%ld of %ld)", gone, cuts);
    CHECK(other == 0, "the state is the old or the new one (%ld are not)", other);
    CHECK(later == 0, "the next save works (%ld do not)", later);
    printf("%s\n", bad ? "FAIL" : "PASS");
    return bad != 0;
}
