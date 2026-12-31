/* #092 headless desk messenger on the Waveshare ESP32-P4 (COM8, LAB ONLY).
 *
 * One image: the SimpleGo core (read only, pinned clone) in TOR_STRICT with
 * the Arti Tor transport (components/simplego_tor, #086), the board's RMII
 * Ethernet as the only uplink with Wi-Fi off (#088), and the wall clock
 * established over Tor without the PC (#090/#092).
 *
 * After power on nothing comes from the PC: no run record, no Wi-Fi
 * credentials (none are built in: neither esp_wifi nor esp_hosted is linked,
 * and the ESP32-C6 radio is held in reset), no time. Start order:
 *   radio off; platform and Tor transport registered, simplego_core_init,
 *   the core's NVS; Ethernet (DHCP without hostname, client id or vendor
 *   class); the flash owner for tor_state and tor_dir (#082);
 *   simplego_core_load (the stored mode reaches transport_mode_changed and
 *   starts Tor; Tor establishes the clock and hands it to the core with
 *   sg_time_set(SG_TIME_SRC_TOR_VERIFIED)); TOR_STRICT; simplego_core_run.
 * There is no SNTP, no DNS and no other direct traffic of the device's own;
 * lwIP counts every connect, DNS lookup and UDP datagram (netcount.c).
 *
 * The serial console (CONFIG_SIMPLEGO_TEST_SERIAL_BY_DEVICE) keeps the test
 * commands of #086 (invite, link, join, msg go to the core) and adds Tor and
 * clock rows. Rows are "SG92 {json}" (app), "SG82 {json}" (Tor), "SG88"
 * (lwIP). Invitation links appear only in the private UART capture
 * ("SG92 LINK"); message texts never appear (length and a 64-bit FNV-1a hash
 * only). */
#include <inttypes.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/time.h>
#include <unistd.h>
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_app_desc.h"
#include "esp_attr.h"
#include "esp_chip_info.h"
#include "esp_eth.h"
#include "esp_eth_mac_esp.h"
#include "esp_event.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "esp_log_timestamp.h"
#include "esp_log.h"
#include "esp_netif.h"
#include "esp_private/esp_clk.h"
#include "esp_psram.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/queue.h"
#include "freertos/task.h"
#include "freertos/idf_additions.h"
#include "nvs_flash.h"
#include "sg_platform.h"
#include "sg_time.h"
#include "sg_transport.h"
#include "simplego_core.h"
#include "simplego_tor.h"
#include "simplego_tor_status.h"
#include "simplego_tor_start.h"
/* #130 (LAB): every PSRAM request and figure of the desk app is the device's PSRAM heap only (it has MALLOC_CAP_DEFAULT, Tor's region has not): never Tor's region. */
#define DESK_PS (MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT | MALLOC_CAP_DEFAULT)
#if __has_include("sg_profile.h")
/* Core b329744 (fix/phone-18t-core): the profile key store comes before the load. */
#include "sg_profile.h"
#define DESK_HAVE_PROFILE 1
#endif

extern void lab_event(const char *, int64_t);
extern void lab_phase(unsigned, unsigned);
extern void lab_alloc_failed(size_t, uint32_t, const char *);
extern unsigned lab_alloc_failures(void);
extern int network_resolver_test(void);
extern int flash_owner_start(bool markers);
extern void netcount_row(const char *tag);
extern void sgtor_service_check_targets(void);
extern void sgtor_service_report(uint32_t tag);
extern size_t sgtor_service_heap(uint64_t *out, size_t n);
extern void sgtor_service_clock_row(void);
extern void sgtor_service_reestimate_now(void);
extern void sgtor_service_exit_path(int cmd);
extern void sgtor_service_ignore_dir(bool on);
extern void sgtor_status_history_print(void);
extern void sgtor_service_prof_row(void);
extern void sgtor_service_mem_row(const char *tag);
extern void sgtor_service_dir_update(bool full);
/* #158 lab: save the directory in use as a new generation (forced). */
extern void sgtor_lab_save_now(void);
/* #161 lab: decode a synthetic x-zstd frame (in the image) through the card path. */
extern void sgtor_lab_zstd_selftest(void);
extern int sgtor_lab_preload(void);
/* #105: new circuits (simplego_tor_start.h). */
extern int sgtor_new_circuits(void);
extern void sgtor_lab_set_warmup(const char *host, uint16_t port, const uint8_t *relay_id);
extern void sgtor_lab_probe_fail_first(void);
extern void sgtor_lab_save_fail(uint32_t n);   /* #114 follow-up (lab) */
extern int64_t sgtor_lab_compact_tamper(void);   /* #119 (lab) */
extern void sgtor_lab_card_bench(void);          /* #122 (lab) */
extern void sgtor_lab_stale_test(void);
/* #115 (lab115.c): display-like load, CPU/stack/TCP sampler, Tor priorities. */
extern void lab115_dispload(const char *arg), lab115_cpusample(bool on), lab115_stacks(bool reset), lab115_torprio(const char *arg);
extern int sd_mount(void);
extern bool sd_mounted(void);
/* #104 lab: the card commands (sdcard.c); each prints its own row. */
extern void sd_info(void), sd_format(void), sd_format16(void), sd_speed(void), sd_seed(void), sd_slots(void), sd_todir(void), sd_keep(int place, bool back);
/* #104: a card this image has not started Tor with yet (no file system, or no
 * marker) holds the start, for the card commands; "torgo" or "torgo sd" goes on. */
#define SD_MARKER "/sdcard/tor104.go"
#define SD_HOLD_S 900
extern void sgtor_lab_dir_store(uint8_t kind);
extern void sgtor_lab_pack(uint8_t level);
extern void sgtor_set_start_ceiling(uint32_t bytes);
extern uint32_t sgtor_release_start_memory(void);
extern void sgtor_service_hw_row(void);
extern void netcount_leaks(uint32_t *tcp_not_tor, uint32_t *dns, uint32_t *udp);

#define C6_ENABLE_GPIO 54
#define PHY_RESET_GPIO 51
#define PHY_ADDR 1
/* 2026-12-10 00:00:00 UTC: the image's build floor; an RTC below it is unset. */
#define BUILD_FLOOR_MS 1796860800000LL

static void clear_private(void *data, size_t n)
{
    volatile uint8_t *p = data;
    while (n--) *p++ = 0;
}

/* ------------------------------------------------------------------ */
/* Ethernet (#088)                                                     */
/* ------------------------------------------------------------------ */
static EventGroupHandle_t state;
static atomic_uint epoch, link_downs, ip_gains;
static int64_t link_down_us;
enum { GOT_IP = 1, LINK_UP = 2 };
unsigned network_epoch(void) { return atomic_load(&epoch); }
/* The board cannot pull its own cable: a loss comes from Sascha (runner). */
int network_request_loss(void) { return -1; }

static void event(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg;
    (void)data;
    int64_t now = esp_timer_get_time();
    if (base == ETH_EVENT && id == ETHERNET_EVENT_CONNECTED) {
        xEventGroupSetBits(state, LINK_UP);
        simplego_tor_status_link(true, SG_TOR_LINK_ETHERNET);
        printf("SG88 {\"event\":\"eth_link\",\"up\":true,\"ms\":%" PRId64 "}\n", now / 1000);
    } else if (base == ETH_EVENT && id == ETHERNET_EVENT_DISCONNECTED) {
        bool had_ip = xEventGroupGetBits(state) & GOT_IP;
        xEventGroupClearBits(state, LINK_UP | GOT_IP);
        atomic_fetch_add(&link_downs, 1);
        link_down_us = now;
        simplego_tor_status_link(false, SG_TOR_LINK_ETHERNET);
        atomic_store(&epoch, (atomic_load(&epoch) + 2u) & ~1u);
        printf("SG88 {\"event\":\"eth_link\",\"up\":false,\"ms\":%" PRId64 "}\n", now / 1000);
        if (had_ip) simplego_tor_network_changed(false);
    } else if (base == IP_EVENT && id == IP_EVENT_ETH_GOT_IP) {
        atomic_store(&epoch, (atomic_load(&epoch) + 2u) | 1u);
        atomic_fetch_add(&ip_gains, 1);
        xEventGroupSetBits(state, GOT_IP);
        printf("SG88 {\"event\":\"eth_ip\",\"up\":true,\"ms\":%" PRId64 ",\"since_link_down_ms\":%" PRId64 "}\n",
               now / 1000, link_down_us ? (now - link_down_us) / 1000 : -1);
        /* #101 lab: the LAN address and gateway, for the outside capture's
         * filter. Only in the private run capture; never published. */
        {
            const ip_event_got_ip_t *g = (const ip_event_got_ip_t *)data;
            printf("SG101 {\"event\":\"lan\",\"ip\":\"" IPSTR "\",\"gw\":\"" IPSTR "\"}\n",
                   IP2STR(&g->ip_info.ip), IP2STR(&g->ip_info.gw));
        }
        simplego_tor_network_changed(true);
    } else if (base == IP_EVENT && id == IP_EVENT_ETH_LOST_IP) {
        bool had_ip = xEventGroupGetBits(state) & GOT_IP;
        xEventGroupClearBits(state, GOT_IP);
        atomic_store(&epoch, (atomic_load(&epoch) + 2u) & ~1u);
        printf("SG88 {\"event\":\"eth_ip\",\"up\":false,\"ms\":%" PRId64 "}\n", now / 1000);
        if (had_ip) simplego_tor_network_changed(false);
    }
}

/* The C6 radio stays in reset: its enable line low, read back. */
static int radio_off(void)
{
    gpio_config_t io = {.pin_bit_mask = 1ULL << C6_ENABLE_GPIO, .mode = GPIO_MODE_INPUT_OUTPUT};
    if (gpio_config(&io) != ESP_OK) return -1;
    if (gpio_set_level(C6_ENABLE_GPIO, 0) != ESP_OK) return -1;
    vTaskDelay(pdMS_TO_TICKS(10));
    return gpio_get_level(C6_ENABLE_GPIO);
}

/* #092 addendum 2: the link loss is simulated in software (the board's ports are
 * PoE): the PHY goes into IEEE power down for N s (link down for the driver,
 * lwIP and Tor), then back up; it negotiates again and DHCP runs again. */
static esp_eth_phy_t *s_phy;
static atomic_bool linkloss_busy;
static void linkloss_task(void *arg)
{
    unsigned secs = (unsigned)(uintptr_t)arg;
    printf("SG92 {\"event\":\"linkloss\",\"phase\":\"down\",\"secs\":%u,\"ms\":%" PRId64 "}\n", secs, esp_timer_get_time() / 1000);
    esp_err_t down = s_phy->pwrctl(s_phy, false);
    vTaskDelay(pdMS_TO_TICKS(secs * 1000));
    esp_err_t up = s_phy->pwrctl(s_phy, true);
    printf("SG92 {\"event\":\"linkloss\",\"phase\":\"up\",\"rc_down\":%d,\"rc_up\":%d,\"ms\":%" PRId64 "}\n", (int)down, (int)up,
           esp_timer_get_time() / 1000);
    atomic_store(&linkloss_busy, false);
    vTaskDelete(NULL);
}
static int linkloss(unsigned secs)
{
    if (!s_phy || secs == 0 || secs > 600 || atomic_exchange(&linkloss_busy, true)) return -1;
    if (xTaskCreate(linkloss_task, "sg92loss", 4096, (void *)(uintptr_t)secs, 4, NULL) == pdPASS) return 0;
    atomic_store(&linkloss_busy, false);
    return -1;
}

/* #118: the Ethernet driver allocates every received frame in internal RAM, and
 * lwIP keeps it there until Tor reads the socket: under the display load a cold
 * start held up to about 117 KB of frames there (t117c). Like the Phone's
 * esp_hosted path (#083: RX copies in PSRAM), each frame is copied into PSRAM
 * and the internal one freed at once; without PSRAM the frame goes on as is.
 * The glue frees the buffer with free(), which takes either. L2 TAP is off. */
static atomic_uint s_rx_psram_fail;
/* Console `ethpsram on|off` (lab, A/B): off passes the internal frame on as before #118. */
static atomic_bool s_rx_psram_on = true;
static void eth_psram_set(bool on)
{
    atomic_store(&s_rx_psram_on, on);
    printf("SG118 {\"event\":\"ethpsram\",\"on\":%s}\n", on ? "true" : "false");
}
static esp_err_t eth_rx_psram(esp_eth_handle_t h, uint8_t *buf, uint32_t len, void *priv, void *info)
{
    (void)h;
    (void)info;
    if (!atomic_load(&s_rx_psram_on)) return esp_netif_receive((esp_netif_t *)priv, buf, len, NULL);
    uint8_t *ps = heap_caps_malloc(len, DESK_PS);
    if (ps) {
        memcpy(ps, buf, len);
        free(buf);
        buf = ps;
    } else {
        atomic_fetch_add(&s_rx_psram_fail, 1);
    }
    return esp_netif_receive((esp_netif_t *)priv, buf, len, NULL);
}

static int ethernet_up(void)
{
    state = xEventGroupCreate();
    if (!state) return 2;
    if (esp_netif_init() != ESP_OK) return 3;
    if (esp_event_loop_create_default() != ESP_OK) return 4;
    if (esp_event_handler_instance_register(ETH_EVENT, ESP_EVENT_ANY_ID, event, NULL, NULL) != ESP_OK ||
        esp_event_handler_instance_register(IP_EVENT, ESP_EVENT_ANY_ID, event, NULL, NULL) != ESP_OK) return 5;
    eth_mac_config_t mac_config = ETH_MAC_DEFAULT_CONFIG();
    eth_esp32_emac_config_t emac = ETH_ESP32_EMAC_DEFAULT_CONFIG();
    esp_eth_mac_t *mac = esp_eth_mac_new_esp32(&emac, &mac_config);
    if (!mac) return 30;
    eth_phy_config_t phy_config = ETH_PHY_DEFAULT_CONFIG();
    phy_config.phy_addr = PHY_ADDR;
    phy_config.reset_gpio_num = PHY_RESET_GPIO;
    esp_eth_phy_t *phy = esp_eth_phy_new_generic(&phy_config);
    if (!phy) return 31;
    s_phy = phy;
    esp_eth_config_t config = ETH_DEFAULT_CONFIG(mac, phy);
    esp_eth_handle_t handle = NULL;
    if (esp_eth_driver_install(&config, &handle) != ESP_OK) return 32;
    esp_netif_config_t netif_config = ESP_NETIF_DEFAULT_ETH();
    esp_netif_t *netif = esp_netif_new(&netif_config);
    if (!netif) return 33;
    /* No hostname in DHCP: an empty name adds no option 12 (lwIP dhcp.c). */
    if (esp_netif_set_hostname(netif, "") != ESP_OK) return 34;
    if (esp_netif_attach(netif, esp_eth_new_netif_glue(handle)) != ESP_OK) return 35;
    /* #118: received frames into PSRAM (after the glue set its own input). */
    if (esp_eth_update_input_path_info(handle, eth_rx_psram, netif) != ESP_OK) return 37;
    if (esp_eth_start(handle) != ESP_OK) return 36;
    return 0;
}

/* ------------------------------------------------------------------ */
/* Clock readings for Tor (#090) and the Tor-verified clock (#092)     */
/* ------------------------------------------------------------------ */
/* The RTC reading at boot, kept only after a soft reset (power stayed on) and
 * only when it is at least the build floor: after power on the clock restarts
 * near the epoch. Advanced with the monotonic timer. */
static int64_t rtc_ms_at_boot, rtc_taken_us;
/* #096 lab ("torcolddir"): one restart in which Tor ignores the stored
 * directory (it stays in flash). The restart is soft, so the RTC is not kept
 * either: the start matches one after power on. */
#define COLD_DIR_MAGIC 0x53473936u
/* #100 lab ("torprobefail"): one restart whose clock probe counts the first
 * stored Guard as failed (not contacted); the directory is used as usual. */
#define PROBE_FAIL_MAGIC 0x53473130u
/* #100 lab ("torstaletest"): one cold restart (stored directory ignored) in
 * which Arti's own floor is the current time, so it refuses consensuses. */
#define STALE_TEST_MAGIC 0x53473131u
/* #103 lab: "torstoresd" restarts with the directory slots on the SD card;
 * "torceil warm|cold MB" restarts with a start ceiling for Tor's heap. */
#define STORE_SD_MAGIC 0x53473132u
#define CEIL_WARM_MAGIC 0x53473133u
#define CEIL_COLD_MAGIC 0x53473134u
static RTC_NOINIT_ATTR uint32_t ceil_mb_flag;
/* #106 lab: "torfit warm|cold KB" restarts as the Phone would leave PSRAM:
 * free PSRAM at Tor's start is cut to KB plus a margin for the rest of the
 * device, and Tor's start ceiling is KB (crossing it: BLOCKED, MEMORY). */
#define FIT_WARM_MAGIC 0x53473136u
#define FIT_COLD_MAGIC 0x53473137u
#define FIT_MARGIN_KB 1536u
static RTC_NOINIT_ATTR uint32_t fit_kb_flag;
/* #112 lab: "torphone warm|cold KB" restarts with the Phone's fragmented
 * PSRAM (about 16.5 MB free, no free block above 2 MB) and the start ceiling KB. */
#define PHONE_WARM_MAGIC 0x53473138u
#define PHONE_COLD_MAGIC 0x53473139u
#define PHONE_FREE_BYTES 16500000u
#define PHONE_MAX_BLOCK 2000000u
static RTC_NOINIT_ATTR uint32_t phone_kb_flag;
static uint32_t phone_kb_boot;
extern void lab_phone_heap(size_t target, size_t max_block);
extern void lab_phone_heap_release(void);
/* #113 lab (lab113.c): an image built with -ArenaKB KB reserves a region of KB
 * for Tor (simplego_tor_set_arena) at a Phone-like boot, from one block taken
 * before the heap is fragmented; outside it the Phone's 16.5 MB free in blocks
 * of at most 1.0 MB. */
extern int lab_arena_reserve(size_t len);
extern void lab_arena_row(const char *tag);
extern int lab_region_wipe(const char *tag);
extern int lab_region_wipe_again(const char *tag);   /* #182 */
extern bool lab_stopped_row(void);
extern void lab_arena_history(const char *tag);
#define PHONE_MAX_BLOCK_ARENA 1000000u
extern int lab_stderr_fail(void);
extern void lab_idle_gaps_start(void);
extern void lab_idle_gaps_row(const char *tag);
extern unsigned sgtor_lab_stderr_probe(void);
static RTC_NOINIT_ATTR uint32_t fit_margin_flag;
static uint32_t fit_kb_boot, fit_margin_boot;
/* #109 lab: "torpack off|on|N" chooses whether Tor deflates its directory
 * texts in RAM (N: level 1..9; on: 1) from the next boot on. Kept across
 * software restarts until changed; a power-on reset means the default (on). */
#define PACK_MAGIC 0x53470000u
static RTC_NOINIT_ATTR uint32_t pack_flag;
static RTC_NOINIT_ATTR uint32_t cold_dir_flag;
static bool cold_dir_boot, probe_fail_boot, stale_test_boot, store_sd_boot;
static uint32_t ceil_mb_boot;
static void rtc_capture(void)
{
    struct timeval tv;
    gettimeofday(&tv, NULL);
    int64_t ms = (int64_t)tv.tv_sec * 1000 + tv.tv_usec / 1000;
    rtc_taken_us = esp_timer_get_time();
    int reason = (int)esp_reset_reason();
    bool soft = reason == ESP_RST_SW || reason == ESP_RST_PANIC || reason == ESP_RST_INT_WDT ||
                reason == ESP_RST_TASK_WDT || reason == ESP_RST_WDT;
    stale_test_boot = cold_dir_flag == STALE_TEST_MAGIC;
    store_sd_boot = cold_dir_flag == STORE_SD_MAGIC;
    ceil_mb_boot = (cold_dir_flag == CEIL_WARM_MAGIC || cold_dir_flag == CEIL_COLD_MAGIC) && ceil_mb_flag <= 30 ? ceil_mb_flag : 0;
    cold_dir_boot = cold_dir_flag == COLD_DIR_MAGIC || stale_test_boot || cold_dir_flag == CEIL_COLD_MAGIC;
    fit_kb_boot = (cold_dir_flag == FIT_WARM_MAGIC || cold_dir_flag == FIT_COLD_MAGIC) && fit_kb_flag >= 1024 && fit_kb_flag <= 30720 ? fit_kb_flag : 0;
    fit_margin_boot = fit_kb_boot && fit_margin_flag >= 512 && fit_margin_flag <= 8192 ? fit_margin_flag : FIT_MARGIN_KB;
    if (cold_dir_flag == FIT_COLD_MAGIC) cold_dir_boot = true;
    phone_kb_boot = (cold_dir_flag == PHONE_WARM_MAGIC || cold_dir_flag == PHONE_COLD_MAGIC) && phone_kb_flag >= 1024 && phone_kb_flag <= 30720 ? phone_kb_flag : 0;
#if defined(DESK_PHONE_HEAP_KB) && DESK_PHONE_HEAP_KB > 0
    /* #112 lab image: a power-on or external reset boots with the Phone's heap
     * (a panic or watchdog restart does not: no boot loop). */
    if (reason == ESP_RST_POWERON || reason == ESP_RST_EXT) phone_kb_boot = DESK_PHONE_HEAP_KB;
#endif
    if (cold_dir_flag == PHONE_COLD_MAGIC) cold_dir_boot = true;
    probe_fail_boot = cold_dir_flag == PROBE_FAIL_MAGIC;
    cold_dir_flag = 0;
    rtc_ms_at_boot = soft && !cold_dir_boot && !probe_fail_boot && !store_sd_boot && !ceil_mb_boot && !fit_kb_boot && !phone_kb_boot && ms >= BUILD_FLOOR_MS ? ms : 0;
    printf("SG92 {\"event\":\"rtc\",\"reset_reason\":%d,\"kept\":%s,\"cold_dir\":%s,\"probe_fail\":%s}\n", reason,
           rtc_ms_at_boot ? "true" : "false", cold_dir_boot ? "true" : "false", probe_fail_boot ? "true" : "false");
}
/* For the Tor session: the RTC after a soft reset, no laboratory start time. */
void desk_start_readings(int64_t *rtc_ms, int64_t *lab_ms)
{
    *rtc_ms = rtc_ms_at_boot ? rtc_ms_at_boot + (esp_timer_get_time() - rtc_taken_us) / 1000 : 0;
    *lab_ms = 0;
}

/* ------------------------------------------------------------------ */
/* Memory rows                                                         */
/* ------------------------------------------------------------------ */
static size_t idle_internal, idle_psram;   /* free with Ethernet up, before core load and Tor */

/* #102: the core's tracked allocator (sg_mem), when the core has one. */
#if __has_include("sg_mem.h")
#include "sg_mem.h"

#define HAVE_SG_MEM 1
#endif

/* #102: every task's stack high-water mark (lowest free bytes), where its
 * stack lies (PSRAM or internal) and its priority, as one row. Task names
 * are the firmware's own (no identifiers). */
static void stacks_row(const char *tag)
{
    static TaskStatus_t tasks[64];
    unsigned count = uxTaskGetSystemState(tasks, 64, NULL);
    printf("SG102 {\"event\":\"stacks\",\"tag\":\"%s\",\"s\":%" PRId64 ",\"tasks\":[", tag, esp_timer_get_time() / 1000000);
    for (unsigned i = 0; i < count; i++) {
        printf("%s[\"%.16s\",%lu,%d,%u]", i ? "," : "", tasks[i].pcTaskName, (unsigned long)tasks[i].usStackHighWaterMark,
               esp_ptr_external_ram(tasks[i].pxStackBase) ? 1 : 0, (unsigned)tasks[i].uxCurrentPriority);
    }
    printf("]}\n");
}

void mem_row(const char *tag)
{
    multi_heap_info_t in, ps;
    heap_caps_get_info(&in, MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL);
    heap_caps_get_info(&ps, DESK_PS);
    uint64_t tor[3] = {0};
    sgtor_service_heap(tor, 3);
    sg_transport_status_t st = {0};
    simplego_tor_transport()->status(&st);
    sg_time_status_t ts = {0};
    sg_time_status(&ts);
    printf("SG92 {\"event\":\"mem\",\"tag\":\"%s\",\"s\":%" PRId64 ",\"internal\":[%zu,%zu,%zu],"
           "\"psram\":[%zu,%zu,%zu],\"idle\":[%zu,%zu],\"tor_heap\":[%" PRIu64 ",%" PRIu64 ",%" PRIu64 "],"
           "\"dma\":%zu,\"tor_state\":%d,\"contacts\":%d,\"time_validity\":%d,\"time_source\":%d,\"alloc_fail\":%u}\n",
           tag, esp_timer_get_time() / 1000000, in.total_free_bytes, in.minimum_free_bytes, in.largest_free_block,
           ps.total_free_bytes, ps.minimum_free_bytes, ps.largest_free_block, idle_internal, idle_psram,
           tor[0], tor[1], tor[2], heap_caps_get_free_size(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL),
           (int)st.state, sg_contact_count(), (int)ts.validity, (int)ts.source, lab_alloc_failures());
    /* #102: PSRAM and internal totals, the core's tracked heap, then the Tor side. */
    size_t core_bytes = 0, core_peak = 0, core_blocks = 0;
#ifdef HAVE_SG_MEM
    sg_mem_stats_t cs = {0};
    sg_mem_stats(&cs);
    core_bytes = cs.bytes; core_peak = cs.peak_bytes; core_blocks = cs.blocks;
#endif
    printf("SG102 {\"event\":\"mem2\",\"tag\":\"%s\",\"s\":%" PRId64 ",\"psram_total\":%zu,\"internal_total\":%zu,"
           "\"core\":[%zu,%zu,%zu],\"rx_psram_fail\":%u}\n", tag, esp_timer_get_time() / 1000000,
           heap_caps_get_total_size(DESK_PS),
           heap_caps_get_total_size(MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL), core_bytes, core_peak, core_blocks,
           atomic_load(&s_rx_psram_fail));
    sgtor_service_mem_row(tag);
    lab_arena_row(tag);
}

static atomic_int fast_samples;     /* 1 s rows while a contact handshake runs */
static void eta_row(void);
/* #133 (lab): the estimate to READY every 5 s while a start runs (not OFF, not
 * READY, not DIR_UPDATE): v2's eta_s and simplego_tor_status_eta()'s basis,
 * progress and uncertain flag, for the board series to put next to the real
 * time to READY. Counts and seconds only. */
static void eta_task(void *arg)
{
    (void)arg;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(5000));
        eta_row();
    }
}

static void eta_row(void)
{
    sg_tor_eta_t e;
    simplego_tor_status_eta(&e);
    if (e.phase == SG_TOR_PHASE_OFF || e.phase == SG_TOR_PHASE_READY || e.phase == SG_TOR_PHASE_DIR_UPDATE) return;
    sg_tor_status_public_v2_t v;
    simplego_tor_status_public_v2(&v);
    printf("SG133 {\"event\":\"eta\",\"ms\":%" PRId64 ",\"phase\":\"%s\",\"eta_s\":%u,\"v2_eta_s\":%u,"
           "\"basis\":%u,\"v2_basis\":%u,\"uncertain\":%u,\"permille\":%u}\n", esp_timer_get_time() / 1000,
           simplego_tor_phase_name((sg_tor_phase_t)e.phase), (unsigned)e.eta_s, (unsigned)v.eta_s,
           (unsigned)e.eta_basis, (unsigned)v.eta_basis, (unsigned)e.uncertain, (unsigned)e.phase_permille);
}

static void mem_task(void *arg)
{
    (void)arg;
    int64_t next = 0;
    for (;;) {
        vTaskDelay(pdMS_TO_TICKS(1000));
        if (atomic_load(&fast_samples) > 0) {
            atomic_fetch_sub(&fast_samples, 1);
            mem_row("handshake");
        } else if (esp_timer_get_time() >= next) {
            next = esp_timer_get_time() + 30000000;
            mem_row("tick");
            /* #102: stacks every other tick (60 s). */
            static unsigned ticks;
            if ((ticks++ & 1) == 0) stacks_row("tick");
        }
    }
}

/* ------------------------------------------------------------------ */
/* Core events (#086)                                                  */
/* ------------------------------------------------------------------ */
static QueueHandle_t events;

static uint64_t fnv64(const char *s)
{
    uint64_t h = 1469598103934665603ull;
    for (; *s; ++s) h = (h ^ (uint8_t)*s) * 1099511628211ull;
    return h;
}

static void on_core_event(const sg_event_t *evt, void *ctx)
{
    (void)ctx;
    if (evt->type == SG_EVT_ENTROPY_FAILED) {
        puts("SG92 {\"event\":\"entropy_failed\"}");
        return;
    }
    bool important = evt->type != SG_EVT_BOOT_STATUS && evt->type != SG_EVT_UPDATE_STATUS;
    if (xQueueSend(events, evt, important ? pdMS_TO_TICKS(200) : 0) != pdTRUE && important)
        printf("SG92 {\"event\":\"event_dropped\",\"type\":%d}\n", (int)evt->type);
}

static void event_task(void *arg)
{
    (void)arg;
    static sg_event_t e;
    static char full[2048];
    for (;;) {
        if (xQueueReceive(events, &e, portMAX_DELAY) != pdTRUE) continue;
        int64_t s = esp_timer_get_time() / 1000;
        switch (e.type) {
        case SG_EVT_MESSAGE:
            printf("SG92 {\"event\":\"msg\",\"ms\":%" PRId64 ",\"c\":%d,\"out\":%s,\"seq\":%" PRIu32 ",\"st\":%d,"
                   "\"len\":%u,\"h\":\"%016" PRIx64 "\"}\n", s, e.contact_idx, e.is_outgoing ? "true" : "false",
                   e.msg_seq, (int)e.status, (unsigned)strlen(e.text), fnv64(e.text));
            break;
        case SG_EVT_DELIVERY_STATUS:
            printf("SG92 {\"event\":\"delivery\",\"ms\":%" PRId64 ",\"c\":%d,\"seq\":%" PRIu32 ",\"st\":%d}\n",
                   s, e.contact_idx, e.msg_seq, (int)e.status);
            break;
        case SG_EVT_SHOW_QR:
            printf("SG92 LINK %s\n", e.text);
            printf("SG92 {\"event\":\"invite\",\"ms\":%" PRId64 ",\"len\":%u}\n", s, (unsigned)strlen(e.text));
            break;
        case SG_EVT_SHOW_QR_FULL:
            if (smp_get_qr_full(full, sizeof(full)) > 0) printf("SG92 LINKFULL %s\n", full);
            clear_private(full, sizeof(full));
            break;
        case SG_EVT_CONNECT_SCANNED:
            atomic_store(&fast_samples, 90);
            mem_row("scanned");
            printf("SG92 {\"event\":\"connect_scanned\",\"ms\":%" PRId64 ",\"c\":%d}\n", s, e.contact_idx);
            break;
        case SG_EVT_CONNECT_NAME:
            printf("SG92 {\"event\":\"connect_name\",\"ms\":%" PRId64 ",\"c\":%d}\n", s, e.contact_idx);
            break;
        case SG_EVT_CONNECT_DONE:
            mem_row("connected");
            printf("SG92 {\"event\":\"connect_done\",\"ms\":%" PRId64 ",\"c\":%d,\"pq\":%d}\n", s, e.contact_idx,
                   (int)sg_contact_pq_status(e.contact_idx));
            break;
        case SG_EVT_LINK_PASTE:
            atomic_store(&fast_samples, 120);
            printf("SG92 {\"event\":\"link_fetch\",\"ms\":%" PRId64 ",\"rc\":%d}\n", s, smp_request_link_fetch(e.text));
            break;
        case SG_EVT_LINK_PREVIEW:
            printf("SG92 {\"event\":\"link_preview\",\"ms\":%" PRId64 ",\"kind\":%d}\n", s, e.contact_idx);
            break;
        case SG_EVT_LINK_CONFIRM:
            atomic_store(&fast_samples, 120);
            mem_row("join");
            smp_request_link_join();
            printf("SG92 {\"event\":\"link_join\",\"ms\":%" PRId64 "}\n", s);
            break;
        case SG_EVT_LINK_DONE:
            printf("SG92 {\"event\":\"link_done\",\"ms\":%" PRId64 ",\"c\":%d}\n", s, e.contact_idx);
            break;
        case SG_EVT_LINK_ERROR:
            printf("SG92 {\"event\":\"link_error\",\"ms\":%" PRId64 ",\"len\":%u}\n", s, (unsigned)strlen(e.text));
            break;
        case SG_EVT_UPDATE_STATUS:
        case SG_EVT_BOOT_STATUS:
            /* Status texts of the core (no names or keys). */
            printf("SG92 {\"event\":\"%s\",\"ms\":%" PRId64 ",\"p\":%d,\"text\":\"", e.type == SG_EVT_BOOT_STATUS ? "boot_status" : "status",
                   s, e.progress);
            for (const char *p = e.text; *p; ++p) if (*p != '"' && *p != '\\' && (uint8_t)*p >= 0x20) putchar(*p);
            puts("\"}");
            break;
        default:
            printf("SG92 {\"event\":\"core_event\",\"ms\":%" PRId64 ",\"type\":%d,\"c\":%d}\n", s, (int)e.type, e.contact_idx);
            break;
        }
        clear_private(&e, sizeof(e));
    }
}

/* ------------------------------------------------------------------ */
/* Serial console                                                      */
/* ------------------------------------------------------------------ */
static void contacts_row(void)
{
    printf("SG92 {\"event\":\"contacts\",\"count\":%d,\"slots\":[", sg_contact_count());
    bool first = true;
    for (int i = 0; i < SG_MAX_CONTACTS; i++) {
        if (!sg_contact_is_active(i)) continue;
        printf("%s{\"c\":%d,\"state\":%d,\"pq\":%d}", first ? "" : ",", i, (int)sg_contact_state(i),
               (int)sg_contact_pq_status(i));
        first = false;
    }
    printf("],\"mode\":%d}\n", (int)simplego_core_transport_mode());
}

/* #096: the status for the screens (simplego_tor_status.h), PUBLIC and
 * UNLOCKED, as one row. Counts, stages and rounded ages only. */
static void torstatus_row(void)
{
    sg_tor_status_public_t p;
    sg_tor_status_unlocked_t u;
    simplego_tor_status_public(&p);
    simplego_tor_status_unlocked(&u);
    printf("SG96 {\"event\":\"torstatus\",\"ms\":%" PRId64 ",\"public\":{\"phase\":\"%s\",\"progress\":%u,"
           "\"blocked\":%u,\"tor_ready\":%s,\"tor_only\":%s,\"leak_direct_tcp\":%" PRIu32 ",\"leak_dns\":%" PRIu32
           ",\"leak_udp\":%" PRIu32 ",\"exit_path\":%u},",
           esp_timer_get_time() / 1000, simplego_tor_phase_name((sg_tor_phase_t)p.phase), p.progress, p.blocked,
           p.tor_ready ? "true" : "false", p.tor_only ? "true" : "false", p.leak_direct_tcp, p.leak_dns, p.leak_udp,
           p.exit_path);
    printf("\"unlocked\":{\"clock_relays_heard\":%u,\"clock_relays_agree\":%u,\"clock_spread_ds\":%u,"
           "\"dir_age_min\":%d,\"dir_relays\":%u,\"phase_done\":%u,\"phase_total\":%u,\"dir_update_pct\":%u,"
           "\"guards_usable\":%u,\"circuits_open\":%u,\"onion_streams\":%u,\"link_type\":%u,\"reconnects\":%u,"
           "\"uptime_min\":%" PRIu32 ",\"tor_heap_half_mb\":%u}}\n",
           u.clock_relays_heard, u.clock_relays_agree, u.clock_spread_ds, u.dir_age_min, u.dir_relays, u.phase_done,
           u.phase_total, u.dir_update_pct, u.guards_usable, u.circuits_open, u.onion_streams, u.link_type,
           u.reconnects, u.uptime_min, u.tor_heap_half_mb);
}

/* #098 lab: the home relay the core opens first (its active relay; an onion
 * host only), for the Tor side's warm-up. Nothing about it is printed. */
static void register_warmup(void)
{
    smp_server_t *s = smp_servers_get_active();
    size_t n = s ? strnlen(s->host, sizeof(s->host)) : 0;
    bool onion = n > 6 && n < sizeof(s->host) && strcmp(s->host + n - 6, ".onion") == 0;
    if (onion) sgtor_lab_set_warmup(s->host, s->port ? s->port : 5223, s->key_hash);
    printf("SG98 {\"event\":\"warmup_set\",\"set\":%s}\n", onion ? "true" : "false");
}

/* #096 lab: stop Tor (the Guard state is flushed), then restart once with the
 * stored directory ignored. */
static void tor_restart_with(uint32_t magic)
{
    int rc = simplego_tor_stop(8000);
    cold_dir_flag = magic;
    printf("SG96 {\"event\":\"cold_dir_restart\",\"stop_rc\":%d,\"probe_fail\":%s}\n", rc,
           magic == PROBE_FAIL_MAGIC ? "true" : "false");
    fflush(stdout);
    vTaskDelay(pdMS_TO_TICKS(200));
    esp_restart();
}
static void torcolddir(void) { tor_restart_with(COLD_DIR_MAGIC); }
/* #100 lab: restart once with the first Guard counted as failed by the probe. */
static void torprobefail(void) { tor_restart_with(PROBE_FAIL_MAGIC); }
/* #100 lab: a cold restart in which Arti refuses every consensus as stale. */
static void torstaletest(void) { tor_restart_with(STALE_TEST_MAGIC); }
static void torstoresd(void) { tor_restart_with(STORE_SD_MAGIC); }
static unsigned ceil_pending_mb; static bool ceil_pending_cold;
static void torceil(void) { ceil_mb_flag = ceil_pending_mb; tor_restart_with(ceil_pending_cold ? CEIL_COLD_MAGIC : CEIL_WARM_MAGIC); }
static uint32_t fit_pending_kb, fit_pending_margin; static bool fit_pending_cold;
static void torfit(void) { fit_kb_flag = fit_pending_kb; fit_margin_flag = fit_pending_margin; tor_restart_with(fit_pending_cold ? FIT_COLD_MAGIC : FIT_WARM_MAGIC); }
static uint32_t phone_pending_kb; static bool phone_pending_cold;
static void torphone(void) { phone_kb_flag = phone_pending_kb; tor_restart_with(phone_pending_cold ? PHONE_COLD_MAGIC : PHONE_WARM_MAGIC); }
/* #112 lab: stop Tor and start it again in the same boot (no restart). */
static void torrestart(void)
{
    int64_t t = esp_timer_get_time();
    int stop = simplego_tor_stop(15000);
    int64_t stopped = esp_timer_get_time();
    vTaskDelay(pdMS_TO_TICKS(500));
    int start = simplego_tor_start();
    printf("SG112 {\"event\":\"torrestart\",\"stop_rc\":%d,\"stop_ms\":%" PRId64 ",\"start_rc\":%d}\n", stop,
           (stopped - t) / 1000, start);
}
/* #156: wait for "fully stopped" (every Tor thread ended, nothing running),
 * every 20 ms, at most 10 s after `t` (the stop's call); `stopped`: when the
 * stop returned. One row `tor_stopped` (#161: also after `torcancelat`). */
void tor_stopped_poll(int64_t t, int64_t stopped, const char *after);
void tor_stopped_poll(int64_t t, int64_t stopped, const char *after)
{
    simplego_tor_stopped_t q = {0};
    uint32_t seen = 0;
    unsigned polls = 0;
    esp_err_t qrc;
    /* #169: Tor's tasks left when only they were (first seen), "name state r". */
    extern size_t sgtor_threads_left(char *out, size_t max);
    char left[160] = "";
    int64_t left_ms = 0;
    while ((qrc = simplego_tor_stopped(&q)) != ESP_OK && esp_timer_get_time() - t < 20000000) {
        seen |= q.running;
        polls++;
        if (q.running == SG_TOR_RUN_TASKS && !left[0]) { (void)sgtor_threads_left(left, sizeof left); left_ms = (esp_timer_get_time() - t) / 1000; }
        vTaskDelay(pdMS_TO_TICKS(20));
    }
    printf("SG156 {\"event\":\"tor_stopped\",\"after\":\"%s\",\"rc\":%d,\"ms\":%" PRId64 ",\"after_stop_return_ms\":%" PRId64 ","
           "\"seen\":%u,\"polls\":%u,\"running\":%u,\"tasks\":%u,\"threads\":%u,\"dir_work\":%u,\"tasks_only\":\"%s\",\"tasks_only_ms\":%" PRId64 "}\n", after, (int)qrc,
           (esp_timer_get_time() - t) / 1000, (esp_timer_get_time() - stopped) / 1000, (unsigned)seen, polls,
           (unsigned)q.running, (unsigned)q.tasks, (unsigned)q.threads, (unsigned)q.dir_work, left, left_ms);
}
/* #113 lab: stop Tor, show the region (nothing of Tor may be left in it),
 * start again in the same boot. */
static void torarenastop(void)
{
    int64_t t = esp_timer_get_time();
    int stop = simplego_tor_stop(15000);
    int64_t stopped = esp_timer_get_time();
    printf("SG113 {\"event\":\"arena_stop\",\"stop_rc\":%d,\"stop_ms\":%" PRId64 "}\n", stop, (stopped - t) / 1000);
    tor_stopped_poll(t, stopped, "arena_stop");
    lab_arena_row("after_stop");
    lab_arena_history("after_stop");
    /* #131: the secure wipe, then the region again (left: Tor's boot-time statics). */
    lab_region_wipe_again("after_stop");
    lab_arena_row("after_wipe");
    vTaskDelay(pdMS_TO_TICKS(500));
    int start = simplego_tor_start();
    printf("SG113 {\"event\":\"arena_restart\",\"start_rc\":%d}\n", start);
}
/* #107: cancel the start that runs, MS after boot, and say
 * when Arti has stopped and Tor's heap is back. */
static uint32_t cancel_at_ms;
static void heap_row(const char *event, int64_t took_ms, int rc)
{
    uint64_t h[3] = {0};
    sgtor_service_heap(h, 3);
    printf("SG107 {\"event\":\"%s\",\"ms\":%lld,\"took_ms\":%lld,\"rc\":%d,\"tor_heap\":%llu,\"psram_free\":%u}\n", event,
           (long long)(esp_timer_get_time() / 1000), (long long)took_ms, rc, (unsigned long long)h[0],
           (unsigned)heap_caps_get_free_size(DESK_PS));
    lab_arena_row(event);
}
static void torcancel(void)
{
    while (esp_timer_get_time() / 1000 < cancel_at_ms) vTaskDelay(pdMS_TO_TICKS(10));
    heap_row("cancel_asked", 0, 0);
    int64_t t0 = esp_timer_get_time();
    int rc = sgtor_start_cancel(10000);
    int64_t t1 = esp_timer_get_time();
    heap_row("cancel_returned", (t1 - t0) / 1000, rc);
    /* #161: the stopped signal, polled as after the other stops. */
    tor_stopped_poll(t0, t1, "cancel");
    uint64_t h[3] = {0};
    bool back = false;
    for (int i = 0; i < 200; i++) {
        sgtor_service_heap(h, 3);
        if (h[0] < 512 * 1024) { back = true; break; }
        vTaskDelay(pdMS_TO_TICKS(50));
    }
    heap_row(back ? "memory_back" : "memory_not_back", (esp_timer_get_time() - t0) / 1000, rc);
    vTaskDelay(pdMS_TO_TICKS(5000));
    heap_row("after_5s", (esp_timer_get_time() - t0) / 1000, rc);
}

/* Rust jobs need more stack than the console task has (#086 d1-r1); they run
 * on this worker, whose 48 KiB stack is in PSRAM (no flash access). */
static QueueHandle_t tor_jobs;
/* #167 lab (lab167.c): a stop at a chosen moment. */
extern void lab167_stop_case(char phase, uint32_t ms, bool net, bool restart);
/* #169 lab (lab169.c): a stop aimed at a phase or a place. */
extern bool lab169_line(const char *line, uint8_t *job);
extern void lab169_stop_at(void);
extern void lab170_longest(void);
/* #172 lab (lab172.c): opens through the transport; the floor raised as 0.161.0 did. */
extern bool lab172_line(const char *line);
extern void sgtor_lab_floor161(bool on);
extern void sgtor_lab_175(uint32_t what);
static char case_phase; static uint32_t case_ms; static bool case_net, case_restart;
static void tor_job_task(void *arg)
{
    (void)arg;
    uint8_t job;
    for (;;) {
        if (xQueueReceive(tor_jobs, &job, portMAX_DELAY) != pdTRUE) continue;
        if (job == 1) { sgtor_service_check_targets(); netcount_row("asked"); }
        else if (job == 2) sgtor_service_report(0);
        else if (job == 3) sgtor_service_clock_row();
        else if (job == 4) printf("SG92 {\"event\":\"tor_cold\",\"rc\":%d}\n", simplego_tor_start_cold());
        else if (job >= 5 && job <= 7) sgtor_service_exit_path(job - 5);
        else if (job == 8) torcolddir();
        else if (job == 11) torprobefail();
        else if (job == 12) torstaletest();
        else if (job == 13) torstoresd();
        else if (job == 14) torceil();
        else if (job == 15) sgtor_release_start_memory();
        else if (job == 16) sd_info();
        /* Not while Tor's slots are files on the card. */
        else if (job == 17 && !store_sd_boot) sd_format();
        else if (job == 36 && !store_sd_boot) sd_format16();   /* #122 lab */
        else if (job == 18) sd_speed();
        else if (job == 19 && !store_sd_boot) sd_seed();
        else if (job == 20) sd_slots();
        else if (job >= 40 && job <= 43) sd_keep(job & 1, job >= 42);   /* #175 lab: the card store and its two copies */
        else if (job == 27) sd_todir();   /* #114 lab: card store -> tor_dir */
        /* #119 lab: a card writer without the key (one row byte, unkeyed digests recomputed). */
        else if (job == 35) sgtor_lab_card_bench();   /* #122 lab: card I/O before/after */
        else if (job == 34) printf("SG119 {\"event\":\"compact_tamper\",\"offset\":%lld}\n", (long long)sgtor_lab_compact_tamper());
        else if (job == 25) torfit();
        else if (job == 30) torphone();
        else if (job == 31) torrestart();
        else if (job == 33) torarenastop();
        else if (job == 32) {
            int fd = lab_stderr_fail();
            unsigned r = fd == 2 ? sgtor_lab_stderr_probe() : 0;
            printf("SG112 {\"event\":\"stderr_test\",\"fd\":%d,\"probe_returned\":%u}\n", fd, r);
        }
        else if (job == 26) torcancel();
        else if (job == 37) lab167_stop_case(case_phase, case_ms, case_net, case_restart);   /* #167 lab */
        else if (job == 38) lab169_stop_at();   /* #169 lab */
        else if (job == 39) lab170_longest();   /* #170 lab */
        else if (job == 24) printf("SG105 {\"event\":\"tornewcirc\",\"rc\":%d,\"ms\":%lld}\n", sgtor_new_circuits(),
                                    (long long)(esp_timer_get_time() / 1000));
        else if (job == 23) printf("SG108 {\"event\":\"torstart\",\"rc\":%d}\n", simplego_tor_start());
        else if (job == 9) sgtor_service_prof_row();
        else if (job == 10) sgtor_service_hw_row();
    }
}
static void tor_job(uint8_t job)
{
    if (!tor_jobs || xQueueSend(tor_jobs, &job, 0) != pdTRUE) printf("SG92 {\"event\":\"job_refused\",\"job\":%u}\n", job);
}

static void console_line(char *line)
{
    if (strcmp(line, "torcheck") == 0) tor_job(1);
    else if (strcmp(line, "report") == 0) tor_job(2);
    else if (strcmp(line, "clock") == 0) tor_job(3);
    else if (strcmp(line, "torcold") == 0) tor_job(4);
    else if (strcmp(line, "reest") == 0) { sgtor_service_reestimate_now(); puts("SG92 {\"event\":\"reest_asked\"}"); }
    else if (strcmp(line, "exitpath") == 0) tor_job(5);
    else if (strcmp(line, "exitpath on") == 0) tor_job(6);
    else if (strcmp(line, "exitpath off") == 0) tor_job(7);
    else if (strcmp(line, "torstatus") == 0) torstatus_row();
    else if (strcmp(line, "torcolddir") == 0) tor_job(8);
    else if (strcmp(line, "torprobefail") == 0) tor_job(11);
    else if (strcmp(line, "torstaletest") == 0) tor_job(12);
    else if (strcmp(line, "torstoresd") == 0) tor_job(13);
    else if (strncmp(line, "torceil ", 8) == 0) {
        /* "torceil warm 12" or "torceil cold 14": megabytes (1..30) */
        ceil_pending_cold = strncmp(line + 8, "cold ", 5) == 0;
        ceil_pending_mb = (unsigned)atoi(line + 8 + (ceil_pending_cold ? 5 : 5));
        if (ceil_pending_mb >= 1 && ceil_pending_mb <= 30) tor_job(14);
        else puts("SG103 {\"event\":\"torceil_refused\"}");
    }
    else if (strcmp(line, "torrelease") == 0) tor_job(15);
    else if (strncmp(line, "torcancelat ", 12) == 0) {
        cancel_at_ms = (uint32_t)atoi(line + 12);
        tor_job(26);
    }
    else if (strncmp(line, "torstopcase ", 12) == 0) {
        /* "torstopcase s 3000 1 0": 3 s into dir_stored, with network changes, no restart */
        unsigned ms = 0; int net = 0, again = 0; char p = 0;
        if (sscanf(line + 12, "%c %u %d %d", &p, &ms, &net, &again) == 4 && (p == 's' || p == 'n') && ms <= 120000) {
            case_phase = p; case_ms = ms; case_net = net != 0; case_restart = again != 0;
            tor_job(37);
        } else puts("SG167 {\"event\":\"torstopcase_refused\"}");
    }
    else if (strncmp(line, "torstopat ", 10) == 0 || strncmp(line, "torstopoff ", 11) == 0 || strncmp(line, "torstopprof ", 12) == 0 || strcmp(line, "torlongest") == 0) {   /* #169 lab */
        uint8_t job = 0;
        if (!lab169_line(line, &job)) puts("SG169 {\"event\":\"torstopat_refused\"}");
        else if (job) tor_job(job);
    }
    else if (strcmp(line, "sdinfo") == 0) tor_job(16);
    else if (strcmp(line, "sdformat") == 0) tor_job(17);
    else if (strcmp(line, "sdformat16") == 0) tor_job(36);
    else if (strcmp(line, "sdspeed") == 0) tor_job(18);
    else if (strcmp(line, "sdseed") == 0) tor_job(19);
    else if (strcmp(line, "sdtodir") == 0) tor_job(27);
    else if (strcmp(line, "compacttamper") == 0) tor_job(34);
    else if (strcmp(line, "cardbench") == 0) tor_job(35);
    else if (strncmp(line, "savefail ", 9) == 0) {
        /* #114 follow-up (lab): the next n directory snapshots fail as out of memory */
        int n = atoi(line + 9);
        if (n >= 0 && n <= 10) { sgtor_lab_save_fail((uint32_t)n); printf("SG114 {\"event\":\"savefail_set\",\"n\":%d}\n", n); }
        else puts("SG114 {\"event\":\"savefail_refused\"}");
    }
    else if (strcmp(line, "sdls") == 0) tor_job(20);
    else if (strcmp(line, "torstart") == 0) tor_job(23);
    else if (strncmp(line, "torpack ", 8) == 0) {
        int level = strcmp(line + 8, "off") == 0 ? 0 : strcmp(line + 8, "on") == 0 ? 1 : atoi(line + 8);
        if (level >= 0 && level <= 9) {
            pack_flag = PACK_MAGIC | (uint32_t)level;
            printf("SG109 {\"event\":\"torpack_set\",\"level\":%d}\n", level);
        } else puts("SG109 {\"event\":\"torpack_refused\"}");
    }
    else if (strcmp(line, "tornewcirc") == 0) tor_job(24);
    else if (strncmp(line, "torfit ", 7) == 0) {
        /* "torfit warm 8550" or "torfit cold 8550": KB for Tor's heap (1024..30720) */
        fit_pending_cold = strncmp(line + 7, "cold ", 5) == 0;
        fit_pending_kb = (uint32_t)atoi(line + 12);
        const char *m = strchr(line + 12, ' ');
        fit_pending_margin = m ? (uint32_t)atoi(m + 1) : FIT_MARGIN_KB;
        if (fit_pending_kb >= 1024 && fit_pending_kb <= 30720) tor_job(25);
        else puts("SG106 {\"event\":\"torfit_refused\"}");
    }
    else if (strcmp(line, "torphone release") == 0) lab_phone_heap_release();
    else if (strncmp(line, "torphone ", 9) == 0) {
        /* "torphone warm 15872" or "torphone cold 15872": the start ceiling in KB */
        phone_pending_cold = strncmp(line + 9, "cold ", 5) == 0;
        phone_pending_kb = (uint32_t)atoi(line + 14);
        if ((phone_pending_cold || strncmp(line + 9, "warm ", 5) == 0) && phone_pending_kb >= 1024 && phone_pending_kb <= 30720) tor_job(30);
        else puts("SG112 {\"event\":\"torphone_refused\"}");
    }
    else if (strcmp(line, "torrestart") == 0) tor_job(31);
    else if (strncmp(line, "dispload ", 9) == 0) lab115_dispload(line + 9);
    else if (strcmp(line, "cpusample on") == 0) lab115_cpusample(true);
    else if (strcmp(line, "cpusample off") == 0) lab115_cpusample(false);
    else if (strcmp(line, "ethpsram on") == 0) eth_psram_set(true);
    else if (strcmp(line, "ethpsram off") == 0) eth_psram_set(false);
    else if (strcmp(line, "torstk") == 0) lab115_stacks(false);
    else if (strcmp(line, "torstk reset") == 0) lab115_stacks(true);
    else if (strncmp(line, "torprio ", 8) == 0) lab115_torprio(line + 8);
    else if (strcmp(line, "torarenastop") == 0) tor_job(33);
    else if (strcmp(line, "torarena") == 0) { lab_arena_row("ask"); lab_arena_history("ask"); }
    else if (strcmp(line, "torstopped") == 0) (void)lab_stopped_row();   /* #182 */
    else if (strcmp(line, "torwipe") == 0) lab_region_wipe("ask");   /* #131: refused (rc 259) while Tor runs */
    else if (strcmp(line, "torstderr") == 0) tor_job(32);
    else if (strcmp(line, "toryield") == 0) lab_idle_gaps_row("asked");
    else if (strcmp(line, "torphases") == 0) sgtor_status_history_print();
    else if (strcmp(line, "torprof") == 0) tor_job(9);
    else if (strcmp(line, "torhw") == 0) tor_job(10);
    else if (strcmp(line, "mem") == 0) mem_row("asked");
    else if (strcmp(line, "stacks") == 0) stacks_row("asked");
    else if (strcmp(line, "torupdate") == 0) sgtor_service_dir_update(false);
    else if (strcmp(line, "torupdatefull") == 0) sgtor_service_dir_update(true);
    else if (strcmp(line, "torsavenow") == 0) sgtor_lab_save_now();
    else if (line[0] == 'x' && lab172_line(line)) {}
    else if (strcmp(line, "torhold off") == 0) sgtor_lab_175(0);
    else if (strcmp(line, "torhold on") == 0) sgtor_lab_175(1);
    else if (strcmp(line, "tordue") == 0) sgtor_lab_175(2);
    else if (strcmp(line, "torsavestate") == 0) sgtor_lab_175(5);
    else if (strcmp(line, "tortimes new") == 0) sgtor_lab_175(6);
    else if (strcmp(line, "tortimes stored") == 0) sgtor_lab_175(7);
    else if (strcmp(line, "tordropanswer") == 0) sgtor_lab_175(8);
    else if (strcmp(line, "torwait stock") == 0) sgtor_lab_175(9);
    else if (strcmp(line, "torwait built") == 0) sgtor_lab_175(10);
    else if (strcmp(line, "torfloorstay on") == 0) sgtor_lab_175(3);
    else if (strcmp(line, "torfloorstay off") == 0) sgtor_lab_175(4);
    else if (strcmp(line, "sdkeep 0") == 0 || strcmp(line, "sdkeep 1") == 0) tor_job((uint8_t)(40 + line[7] - '0'));
    else if (strcmp(line, "sdback 0") == 0 || strcmp(line, "sdback 1") == 0) tor_job((uint8_t)(42 + line[7] - '0'));
    else if (strcmp(line, "torfloor161 on") == 0) sgtor_lab_floor161(true);
    else if (strcmp(line, "torfloor161 off") == 0) sgtor_lab_floor161(false);
    else if (strcmp(line, "zstdtest") == 0) sgtor_lab_zstd_selftest();
    else if (strcmp(line, "contacts") == 0) contacts_row();
    else if (strcmp(line, "net") == 0) netcount_row("asked");
    else if (strncmp(line, "linkloss ", 9) == 0) printf("SG92 {\"event\":\"linkloss_asked\",\"rc\":%d}\n", linkloss((unsigned)atoi(line + 9)));
    else if (!simplego_core_test_line(line)) printf("SG92 {\"event\":\"unknown_line\",\"len\":%u}\n", (unsigned)strlen(line));
}

static void console_task(void *arg)
{
    (void)arg;
    static char line[2048];
    size_t n = 0;
    uint8_t c;
    for (;;) {
        if (uart_read_bytes(UART_NUM_0, &c, 1, pdMS_TO_TICKS(200)) != 1) continue;
        if (c != '\r' && c != '\n') {
            if (n < sizeof(line) - 1) line[n++] = (char)c;
            continue;
        }
        if (n == 0) continue;
        line[n] = '\0';
        console_line(line);
        clear_private(line, n);
        n = 0;
    }
}

/* ------------------------------------------------------------------ */
/* Platform for the core                                               */
/* ------------------------------------------------------------------ */
static bool network_up(void) { return state && (xEventGroupGetBits(state) & GOT_IP); }

static void transport_mode_changed(sg_transport_mode_t mode)
{
    int rc = mode == SG_TRANSPORT_TOR_STRICT ? simplego_tor_start() : simplego_tor_stop(400);
    printf("SG92 {\"event\":\"mode_changed\",\"mode\":%d,\"rc\":%d,\"ms\":%" PRId64 "}\n", (int)mode, rc,
           esp_timer_get_time() / 1000);
}

static const sg_platform_t platform = {
    .network_up = network_up,
    .transport_mode_changed = transport_mode_changed,
};

static void fail(const char *what, int rc)
{
    printf("SG27 {\"event\":\"result\",\"status\":\"FAIL\",\"reason\":\"%s\",\"rc\":%d}\n", what, rc);
}

/* #104: card commands before Tor starts, on the main task. True: "torgo sd". */
static bool sd_hold(void)
{
    if (uart_driver_install(UART_NUM_0, 4096, 0, 0, NULL, 0) != ESP_OK) return false;
    printf("SG104 {\"event\":\"hold\",\"seconds\":%d}\n", SD_HOLD_S);
    static char line[64];
    size_t n = 0;
    uint8_t c;
    bool to_sd = false;
    for (int64_t end = esp_timer_get_time() + SD_HOLD_S * 1000000LL; esp_timer_get_time() < end;) {
        if (uart_read_bytes(UART_NUM_0, &c, 1, pdMS_TO_TICKS(200)) != 1) continue;
        if (c != '\r' && c != '\n') {
            if (n + 1 < sizeof(line)) line[n++] = (char)c;
            continue;
        }
        line[n] = 0;
        n = 0;
        if (strcmp(line, "sdinfo") == 0) sd_info();
        else if (strcmp(line, "sdformat") == 0) sd_format();
        else if (strcmp(line, "sdformat16") == 0) sd_format16();
        else if (strcmp(line, "sdspeed") == 0) sd_speed();
        else if (strcmp(line, "sdseed") == 0) sd_seed();
        else if (strcmp(line, "sdls") == 0) sd_slots();
        else if (strcmp(line, "torgo") == 0) break;
        else if (strcmp(line, "torgo sd") == 0) { to_sd = true; break; }
        /* #115 (lab): set before Tor starts */
        else if (strncmp(line, "dispload ", 9) == 0) lab115_dispload(line + 9);
        else if (strcmp(line, "cpusample on") == 0) lab115_cpusample(true);
        else if (strcmp(line, "ethpsram on") == 0) eth_psram_set(true);
        else if (strcmp(line, "ethpsram off") == 0) eth_psram_set(false);
        else if (strncmp(line, "torprio ", 8) == 0) lab115_torprio(line + 8);
    }
    FILE *m = fopen(SD_MARKER, "w");
    if (m) fclose(m);
    printf("SG104 {\"event\":\"torgo\",\"sd\":%s,\"marker\":%s,\"ms\":%lld}\n", to_sd ? "true" : "false",
           m ? "true" : "false", (long long)(esp_timer_get_time() / 1000));
    return to_sd;
}

void app_main(void)
{
    esp_chip_info_t chip;
    esp_chip_info(&chip);
    uint32_t flash_bytes = 0;
    esp_flash_get_physical_size(NULL, &flash_bytes);
    const esp_app_desc_t *app = esp_app_get_description();
    printf("SG27 {\"event\":\"reset_reason\",\"code\":%d}\n", (int)esp_reset_reason());
    rtc_capture();
    printf("SG27 {\"event\":\"boot\",\"experiment\":\"092\",\"board\":\"waveshare-p4-poe\",\"uplink\":\"ethernet\",\"elf_sha256\":\"");
    for (unsigned i = 0; i < sizeof(app->app_elf_sha256); ++i) printf("%02x", app->app_elf_sha256[i]);
    printf("\",\"flash_bytes\":%" PRIu32 ",\"psram_bytes\":%zu,\"cpu_hz\":%d,\"revision\":%u,\"core\":\"%s\"}\n",
           flash_bytes, esp_psram_get_size(), esp_clk_cpu_freq(), chip.revision, simplego_core_version());
    /* Logs: the core's own warnings (no secrets by design); IDF's netif logs
     * (addresses) stay off. */
    esp_log_level_set("*", ESP_LOG_WARN);
    esp_log_level_set("esp_netif_handlers", ESP_LOG_NONE);
    esp_log_level_set("esp_netif_lwip", ESP_LOG_NONE);
    esp_log_level_set("esp_eth", ESP_LOG_NONE);
    /* Receipts per contact (#092 addendum 2): the core's "Receipt matched" lines
     * name the contact by its index only. */
    esp_log_level_set("RCPT", ESP_LOG_INFO);
    /* #101: core Phone 19b logs its batched subscription ("SUB: subscribed
     * m queues in X ms") at INFO. */
    esp_log_level_set("SUB", ESP_LOG_INFO);
    heap_caps_register_failed_alloc_callback(lab_alloc_failed);
    if (flash_bytes != 32 * 1024 * 1024 || esp_psram_get_size() != 32 * 1024 * 1024) { fail("board", 1); return; }
    lab_phase(1, 0);
    /* #098: the ESP log clock counts from the CPU reset, esp_timer from the
     * app's start: one row with both, to put the core's log lines on the
     * timer's time line. */
    printf("SG98 {\"event\":\"clocks\",\"log_ms\":%lu,\"timer_ms\":%lld}\n",
           (unsigned long)esp_log_timestamp(), (long long)(esp_timer_get_time() / 1000));

    int level = radio_off();
    printf("SG88 {\"event\":\"radio\",\"wifi_linked\":false,\"c6_enable_gpio\":%d,\"c6_enable_level\":%d}\n",
           C6_ENABLE_GPIO, level);
    if (level != 0) { fail("radio", 26); return; }

    simplego_core_set_platform(&platform);
    if (simplego_core_register_tor_transport(simplego_tor_transport()) != 0) { fail("register", 2); return; }
#if (defined(DESK_ARENA_BYTES) && DESK_ARENA_BYTES > 0)
    /* #133: Tor's region before simplego_tor_init(): the service's statics
     * (sgtor_service_init: the service record, its link and counters, the
     * status text, the logger; 10 blocks, about 200 B) are Tor's first Rust
     * allocations. Made before the region they stayed outside it for the boot
     * (#132: rust_outside 200 B). The Phone-like heap is still made after it. */
    if (phone_kb_boot) (void)lab_arena_reserve((size_t)DESK_ARENA_BYTES);
#endif
    simplego_tor_init();
    simplego_tor_status_set_net_counts(netcount_leaks);
    if (simplego_tor_status_init() != 0) { fail("tor_status", 9); return; }
    if (cold_dir_boot) sgtor_service_ignore_dir(true);
    if (probe_fail_boot) sgtor_lab_probe_fail_first();
    if (stale_test_boot) sgtor_lab_stale_test();
    /* #103: the SD card is probed on every boot (one row); its slots are used
     * only after "torstoresd" (a missing card then means memory only). */
    int sd = sd_mount();
    if (flash_owner_start(true) != 0) { fail("flash_owner", 64); return; }
    if (sd == -1 || (sd == 0 && access(SD_MARKER, F_OK) != 0)) store_sd_boot = sd_hold() || store_sd_boot;
    if (store_sd_boot) sgtor_lab_dir_store(sd_mounted() ? 1 : 2);
    if (ceil_mb_boot) {
        sgtor_set_start_ceiling(ceil_mb_boot * 1024u * 1024u);
        printf("SG103 {\"event\":\"start_ceiling\",\"mb\":%u}\n", (unsigned)ceil_mb_boot);
    }
    /* #097: the flash owner first, then the stored directory is loaded and
     * parsed ahead on other threads while the network and the core come up. */
    /* #106: the Phone's PSRAM for Tor (torfit): reserve the rest in 1 MiB pieces. */
    if (fit_kb_boot) {
        size_t before = heap_caps_get_free_size(DESK_PS);
        size_t target = ((size_t)fit_kb_boot + fit_margin_boot) * 1024u;
        size_t reserved = 0;
        while (before - reserved > target + (1u << 20)) {
            if (!heap_caps_malloc(1u << 20, DESK_PS)) break;
            reserved += 1u << 20;
        }
        sgtor_set_start_ceiling(fit_kb_boot * 1024u);
        printf("SG106 {\"event\":\"fit\",\"kb\":%u,\"margin_kb\":%u,\"psram_free_before\":%u,\"reserved\":%u,"
               "\"psram_free_after\":%u,\"cold\":%s}\n", (unsigned)fit_kb_boot, (unsigned)fit_margin_boot, (unsigned)before,
               (unsigned)reserved, (unsigned)heap_caps_get_free_size(DESK_PS),
               cold_dir_boot ? "true" : "false");
    }
    /* #112: the Phone's fragmented PSRAM (torphone) and its start ceiling. */
    if (phone_kb_boot) {
#if (defined(DESK_ARENA_KB) && DESK_ARENA_KB > 0) || (defined(DESK_ARENA_BYTES) && DESK_ARENA_BYTES > 0)
        /* #113: the region first, from one block, then the Phone-like heap outside it.
         * #130: the region is all of Tor (bytes, DESK_ARENA_BYTES, when given). */
#if defined(DESK_ARENA_BYTES) && DESK_ARENA_BYTES > 0
        /* #133: reserved before simplego_tor_init() (above). */
#else
        (void)lab_arena_reserve((size_t)DESK_ARENA_KB * 1024u);
#endif
        lab_phone_heap(PHONE_FREE_BYTES, PHONE_MAX_BLOCK_ARENA);
#else
        lab_phone_heap(PHONE_FREE_BYTES, PHONE_MAX_BLOCK);
#endif
        sgtor_set_start_ceiling(phone_kb_boot * 1024u);
        printf("SG112 {\"event\":\"phone\",\"kb\":%u,\"cold\":%s}\n", (unsigned)phone_kb_boot, cold_dir_boot ? "true" : "false");
    }
    lab_idle_gaps_start();
    /* #109: the packing chosen with "torpack" (default: on, level 1). */
    if ((pack_flag & 0xffff0000u) == PACK_MAGIC && (pack_flag & 0xffffu) <= 9) {
        sgtor_lab_pack((uint8_t)(pack_flag & 0xffu));
        printf("SG109 {\"event\":\"pack\",\"level\":%u}\n", (unsigned)(pack_flag & 0xffu));
    } else {
        printf("SG109 {\"event\":\"pack\",\"level\":1,\"default\":true}\n");
    }
    lab_event("tor_preload", sgtor_lab_preload());
    int rc = simplego_core_init();
    if (rc != 0) { fail("core_init", rc); return; }
    /* A test build of the core registers its fault-injecting test transport as the
     * Tor transport in simplego_core_init (CONFIG_SIMPLEGO_TEST_TRANSPORT, for its
     * "tt count"): Arti takes the place again before anything opens. */
    if (simplego_core_register_tor_transport(simplego_tor_transport()) != 0) { fail("register_again", 2); return; }
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        /* Never erased by this image: the core's contacts live there. */
        fail("core_nvs", err);
        return;
    }
    if (err != ESP_OK) { fail("nvs", err); return; }
#if DESK_HAVE_PROFILE
    /* The key store (sg_profile.h): opens the profile without a calculator, moving
     * the core's plaintext state of an older version into it. A headless desk
     * cannot enter a calculation: a locked store stops here. */
    sg_profile_boot_t pb = sg_profile_boot();
    printf("SG92 {\"event\":\"profile\",\"boot\":%d}\n", (int)pb);
    if (pb != SG_PROFILE_OPEN) { fail("profile", (int)pb); return; }
#endif
    if (network_resolver_test() != 0) { fail("resolver", 25); return; }
    if (!uart_is_driver_installed(UART_NUM_0) && uart_driver_install(UART_NUM_0, 4096, 0, 0, NULL, 0) != ESP_OK) { fail("uart", 13); return; }

    int64_t t_eth = esp_timer_get_time();
    rc = ethernet_up();
    if (rc) { fail("ethernet", rc); return; }
    /* Headless: without a cable the device still starts; Tor waits for the link. */
    EventBits_t bits = xEventGroupWaitBits(state, GOT_IP, pdFALSE, pdFALSE, pdMS_TO_TICKS(30000));
    lab_event("eth_ip_us", bits & GOT_IP ? esp_timer_get_time() - t_eth : -1);
    netcount_row("ip");
    idle_internal = heap_caps_get_free_size(MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL);
    idle_psram = heap_caps_get_free_size(DESK_PS);
    lab_phase(2, 0);
    /* Tor's threads take their stacks from PSRAM (simplego_tor_start, #086). */

    events = xQueueCreate(24, sizeof(sg_event_t));
    if (!events || xTaskCreate(event_task, "sg92evt", 6144, NULL, 5, NULL) != pdPASS ||
        xTaskCreate(mem_task, "sg92mem", 4096, NULL, 3, NULL) != pdPASS) { fail("tasks", 3); return; }
    /* #133 (lab): the estimate row, on its own PSRAM stack (it calls into the Tor archive). */
    if (xTaskCreatePinnedToCoreWithCaps(eta_task, "sg133eta", 8192, NULL, 2, NULL, tskNO_AFFINITY, DESK_PS) != pdPASS) {
        fail("tasks", 3);
        return;
    }
    tor_jobs = xQueueCreate(4, 1);
    if (!tor_jobs || xTaskCreatePinnedToCoreWithCaps(tor_job_task, "sg92tor", 48 * 1024, NULL, 3, NULL, tskNO_AFFINITY,
                                                     DESK_PS) != pdPASS) { fail("tor_jobs", 8); return; }
    simplego_core_set_event_handler(on_core_event, NULL);
    if (simplego_core_load() != 0) { fail("core_load", 4); return; }
    register_warmup();
    if (simplego_core_transport_mode() != SG_TRANSPORT_TOR_STRICT) {
        rc = simplego_core_set_transport_mode(SG_TRANSPORT_TOR_STRICT, 10000);
        lab_event("set_tor_strict", rc);
    }
    if (simplego_core_transport_mode() != SG_TRANSPORT_TOR_STRICT) { fail("tor_strict", 5); return; }
    simplego_core_mount_storage();
    if (xTaskCreate(console_task, "sg92con", 6144, NULL, 4, NULL) != pdPASS) { fail("console", 6); return; }
    mem_row("start");
    puts("SG92 {\"event\":\"core_run\"}");
    simplego_core_run();
    fail("core_run_returned", 7);
}
