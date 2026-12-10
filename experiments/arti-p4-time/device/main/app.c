/* #090 Tor over Ethernet with a clock that does not come from the PC (COM8, LAB ONLY).
 *
 * #088 image with the clock of #090: the run record carries no time in normal
 * runs. Rust establishes the wall clock from the floor in flash and the
 * NETINFO time of authenticated relays; C passes it only two readings:
 *   - the RTC (gettimeofday) when the chip came back from a soft reset with
 *     power on and the clock was set before (otherwise 0),
 *   - a laboratory start time, only when the runner injects a wrong one (else 0).
 *
 * The #084 Tor client (the Rust archive's tor_live) with the board's RMII
 * Ethernet (IP101 PHY) as the only uplink:
 *   - Wi-Fi is off: neither esp_wifi nor esp_hosted is linked into this image,
 *     and the ESP32-C6 radio is held in reset through its enable line (GPIO54
 *     driven low for the whole run, read back and reported).
 *   - Ethernet: ESP32-P4 EMAC with the generic IEEE 802.3 PHY driver (PHY
 *     address 1, reset GPIO51, MDC 31, MDIO 52, 50 MHz reference clock from the
 *     PHY on GPIO50), DHCP client without a hostname, client id or vendor class.
 *   - The run record "SG90" (CRC-checked, 17 bytes) carries the run mode and a
 *     laboratory start time (0 in normal runs). No SNTP, no PC time.
 *   - lwIP counters and the DHCP inspection are in netcount.c.
 * Rust sees the link through network_epoch(): odd while the interface has an
 * address. A cable pull clears it; the cable back and DHCP set it again. */
#include <inttypes.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/time.h>
#include "driver/gpio.h"
#include "driver/uart.h"
#include "esp_app_desc.h"
#include "esp_chip_info.h"
#include "esp_eth.h"
#include "esp_eth_mac_esp.h"
#include "esp_event.h"
#include "esp_flash.h"
#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "esp_netif.h"
#include "esp_private/esp_clk.h"
#include "esp_psram.h"
#include "esp_pthread.h"
#include "esp_rom_crc.h"
#include "esp_system.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/event_groups.h"
#include "freertos/task.h"
#include "entropy.h"

extern int tor_live(int64_t lab_ms, int64_t rtc_ms, unsigned mode);

/* 2026-12-10 00:00:00 UTC: the image's build floor; an RTC below it is unset. */
#define BUILD_FLOOR_MS 1796860800000LL
extern int flash_owner_start(bool markers);
extern int network_resolver_test(void);
extern unsigned platform_storage_calls(void);
extern void netcount_row(const char *tag);

#define C6_ENABLE_GPIO 54
#define PHY_RESET_GPIO 51
#define PHY_ADDR 1

/* ------------------------------------------------------------------ */
/* Allocation (#080/#082) and the C heap of the Tor archive (#088)     */
/* ------------------------------------------------------------------ */
static atomic_uint failures[3];
static const unsigned caps[] = {MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL, MALLOC_CAP_8BIT | MALLOC_CAP_SPIRAM};
static void failed(size_t bytes, uint32_t requested, const char *function)
{
    (void)bytes;
    (void)function;
    unsigned tier = requested & MALLOC_CAP_SPIRAM ? 1 : requested & MALLOC_CAP_INTERNAL ? 0 : 2;
    atomic_fetch_add_explicit(&failures[tier], 1, memory_order_relaxed);
}
unsigned lab_alloc_failures(void)
{
    return atomic_load(&failures[0]) + atomic_load(&failures[1]) + atomic_load(&failures[2]);
}
/* Every Rust allocation goes to PSRAM. */
void *lab_alloc(size_t bytes, size_t alignment) { return heap_caps_aligned_alloc(alignment, bytes, caps[1]); }
/* C code inside the Tor archive (zstd, SQLite, ring) is linked with malloc,
 * calloc, realloc and free renamed to these (build script, objcopy), so it
 * allocates from PSRAM and is counted. A pointer that did not come from here
 * may still reach tor_c_free; the counter is signed for that reason. */
static atomic_int_fast64_t c_now, c_peak, c_take;
static void c_add(int64_t d)
{
    int64_t now = atomic_fetch_add(&c_now, d) + d;
    int64_t p = atomic_load(&c_peak);
    while (now > p && !atomic_compare_exchange_weak(&c_peak, &p, now)) {}
    p = atomic_load(&c_take);
    while (now > p && !atomic_compare_exchange_weak(&c_take, &p, now)) {}
}
void *tor_c_malloc(size_t bytes)
{
    void *p = heap_caps_malloc(bytes, caps[1]);
    if (p) c_add((int64_t)heap_caps_get_allocated_size(p));
    return p;
}
void *tor_c_calloc(size_t n, size_t bytes)
{
    void *p = heap_caps_calloc(n, bytes, caps[1]);
    if (p) c_add((int64_t)heap_caps_get_allocated_size(p));
    return p;
}
void *tor_c_realloc(void *old, size_t bytes)
{
    int64_t before = old ? (int64_t)heap_caps_get_allocated_size(old) : 0;
    void *p = heap_caps_realloc(old, bytes, caps[1]);
    if (p) c_add((int64_t)heap_caps_get_allocated_size(p) - before);
    else if (bytes == 0 && old) c_add(-before);
    return p;
}
void tor_c_free(void *p)
{
    if (!p) return;
    c_add(-(int64_t)heap_caps_get_allocated_size(p));
    heap_caps_free(p);
}
size_t tor_c_heap(size_t *out, size_t n)
{
    if (n < 2) return 0;
    int64_t now = atomic_load(&c_now);
    out[0] = now > 0 ? (size_t)now : 0;
    out[1] = (size_t)atomic_load(&c_peak);
    return 2;
}
/* Peak since the previous call; restarts it at the current level. */
size_t tor_c_heap_take(void)
{
    int64_t now = atomic_load(&c_now);
    int64_t p = atomic_exchange(&c_take, now);
    return p > 0 ? (size_t)p : 0;
}
int lab_external(const void *p) { return esp_ptr_external_ram(p); }
int lab_core(void) { return xPortGetCoreID(); }
int lab_profile(void) { return 'E'; }

void lab_event(const char *event, int64_t value)
{
    printf("SG27 {\"event\":\"%s\",\"value\":%" PRId64 "}\n", event, value);
}
static unsigned sequence;
void lab_phase(unsigned phase, unsigned cycle)
{
    struct { size_t free, min, largest; } sample[2];
    for (unsigned i = 0; i < 2; ++i) {
        multi_heap_info_t info;
        heap_caps_get_info(&info, caps[i]);
        sample[i].free = info.total_free_bytes;
        sample[i].min = info.minimum_free_bytes;
        sample[i].largest = info.largest_free_block;
    }
    printf("SG27 {\"event\":\"phase\",\"seq\":%u,\"phase\":%u,\"cycle\":%u,\"us\":%" PRId64
           ",\"internal\":[%zu,%zu,%zu,%u],\"psram\":[%zu,%zu,%zu,%u],\"tasks\":%u}\n",
           ++sequence, phase, cycle, esp_timer_get_time(), sample[0].free, sample[0].min, sample[0].largest,
           atomic_load(&failures[0]), sample[1].free, sample[1].min, sample[1].largest, atomic_load(&failures[1]),
           (unsigned)uxTaskGetNumberOfTasks());
}

/* #082: task watchdog events, idle priority for Tor threads. */
static atomic_uint wdt_events;
void esp_task_wdt_isr_user_handler(void) { atomic_fetch_add(&wdt_events, 1); }
unsigned tor_wdt_events(void) { return atomic_load(&wdt_events); }
void tor_lower_priority(void) { vTaskPrioritySet(NULL, tskIDLE_PRIORITY); }

/* ------------------------------------------------------------------ */
/* Link state                                                          */
/* ------------------------------------------------------------------ */
static EventGroupHandle_t state;
static atomic_uint epoch;
static atomic_uint link_downs, ip_gains;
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
        printf("SG88 {\"event\":\"eth_link\",\"up\":true,\"ms\":%" PRId64 "}\n", now / 1000);
    } else if (base == ETH_EVENT && id == ETHERNET_EVENT_DISCONNECTED) {
        xEventGroupClearBits(state, LINK_UP | GOT_IP);
        atomic_fetch_add(&link_downs, 1);
        link_down_us = now;
        atomic_store(&epoch, (atomic_load(&epoch) + 2u) & ~1u);
        printf("SG88 {\"event\":\"eth_link\",\"up\":false,\"ms\":%" PRId64 "}\n", now / 1000);
    } else if (base == IP_EVENT && id == IP_EVENT_ETH_GOT_IP) {
        atomic_store(&epoch, (atomic_load(&epoch) + 2u) | 1u);
        atomic_fetch_add(&ip_gains, 1);
        xEventGroupSetBits(state, GOT_IP);
        printf("SG88 {\"event\":\"eth_ip\",\"up\":true,\"ms\":%" PRId64 ",\"since_link_down_ms\":%" PRId64 "}\n",
               now / 1000, link_down_us ? (now - link_down_us) / 1000 : -1);
    } else if (base == IP_EVENT && id == IP_EVENT_ETH_LOST_IP) {
        xEventGroupClearBits(state, GOT_IP);
        atomic_store(&epoch, (atomic_load(&epoch) + 2u) & ~1u);
        printf("SG88 {\"event\":\"eth_ip\",\"up\":false,\"ms\":%" PRId64 "}\n", now / 1000);
    }
}

/* ------------------------------------------------------------------ */
/* Resource rows for the Rust session (#082)                           */
/* ------------------------------------------------------------------ */
void tor_stacks(unsigned phase)
{
    static TaskStatus_t tasks[40];
    unsigned count = uxTaskGetSystemState(tasks, 40, NULL);
    for (unsigned i = 0; i < count; i++) {
        uint32_t hash = 2166136261u;
        for (const char *p = tasks[i].pcTaskName; *p; ++p) hash = (hash ^ (uint8_t)*p) * 16777619u;
        printf("SG52 STACK %u %08lx %lu\n", phase, (unsigned long)hash, (unsigned long)tasks[i].usStackHighWaterMark);
    }
}
size_t tor_resources(int64_t *out, size_t n)
{
    if (n < 10) return 0;
    multi_heap_info_t in, ps;
    heap_caps_get_info(&in, caps[0]);
    heap_caps_get_info(&ps, caps[1]);
    out[0] = in.total_free_bytes; out[1] = in.minimum_free_bytes; out[2] = in.largest_free_block;
    out[3] = ps.total_free_bytes; out[4] = ps.minimum_free_bytes; out[5] = ps.largest_free_block;
    out[6] = heap_caps_get_free_size(MALLOC_CAP_DMA | MALLOC_CAP_INTERNAL);
    out[7] = uxTaskGetNumberOfTasks();
    out[8] = atomic_load(&epoch);
    out[9] = lab_alloc_failures();
    return 10;
}
void tor_set_libc_time(int64_t ms)
{
    struct timeval tv = {.tv_sec = ms / 1000, .tv_usec = (ms % 1000) * 1000};
    settimeofday(&tv, NULL);
}

/* ------------------------------------------------------------------ */
/* Bring-up                                                            */
/* ------------------------------------------------------------------ */
static void clear_private(void *data, size_t n)
{
    volatile uint8_t *p = data;
    while (n--) *p++ = 0;
}

/* "SG90", laboratory start time in UTC milliseconds (little endian, 0 = none),
 * run mode, CRC-32 of the first 13 bytes. */
static int provision(int64_t *lab_ms, unsigned *mode)
{
    uint8_t buf[17] = {0};
    int64_t until = esp_timer_get_time() + 60000000;
    size_t pos = 0;
    if (uart_flush_input(UART_NUM_0) != ESP_OK) return 50;
    puts("SG90 INPUT");
    fflush(stdout);
    while (pos < sizeof(buf) && esp_timer_get_time() < until) {
        int n = uart_read_bytes(UART_NUM_0, buf + pos, sizeof(buf) - pos, pdMS_TO_TICKS(100));
        if (n < 0) return 51;
        pos += n;
    }
    if (pos != sizeof(buf)) return 52;
    if (memcmp(buf, "SG90", 4)) return 53;
    uint32_t crc;
    memcpy(&crc, buf + 13, sizeof(crc));
    if (esp_rom_crc32_le(0, buf, 13) != crc) return 54;
    memcpy(lab_ms, buf + 4, sizeof(*lab_ms));
    *mode = buf[12];
    unsigned m = *mode & 0x7f;
    if (!(m == 0 || m == 8 || m == 9 || m == 10)) return 55;
    clear_private(buf, sizeof(buf));
    return 0;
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

static esp_netif_t *eth_netif;
static int ethernet_up(void)
{
    eth_mac_config_t mac_config = ETH_MAC_DEFAULT_CONFIG();
    eth_esp32_emac_config_t emac = ETH_ESP32_EMAC_DEFAULT_CONFIG();
    esp_eth_mac_t *mac = esp_eth_mac_new_esp32(&emac, &mac_config);
    if (!mac) return 30;
    eth_phy_config_t phy_config = ETH_PHY_DEFAULT_CONFIG();
    phy_config.phy_addr = PHY_ADDR;
    phy_config.reset_gpio_num = PHY_RESET_GPIO;
    esp_eth_phy_t *phy = esp_eth_phy_new_generic(&phy_config);
    if (!phy) return 31;
    esp_eth_config_t config = ETH_DEFAULT_CONFIG(mac, phy);
    esp_eth_handle_t handle = NULL;
    if (esp_eth_driver_install(&config, &handle) != ESP_OK) return 32;
    esp_netif_config_t netif_config = ESP_NETIF_DEFAULT_ETH();
    eth_netif = esp_netif_new(&netif_config);
    if (!eth_netif) return 33;
    /* No hostname in DHCP: an empty name adds no option 12 (lwIP dhcp.c). */
    if (esp_netif_set_hostname(eth_netif, "") != ESP_OK) return 34;
    if (esp_netif_attach(eth_netif, esp_eth_new_netif_glue(handle)) != ESP_OK) return 35;
    if (esp_eth_start(handle) != ESP_OK) return 36;
    return 0;
}

static void deadline(void *unused)
{
    (void)unused;
    puts("SG27 {\"event\":\"result\",\"status\":\"FAIL\",\"reason\":\"deadline\"}");
    abort();
}

/* #090: the RTC reading at boot, kept only after a soft reset (power stayed on)
 * and only when it is at least the build floor: after power-on the clock
 * restarts near the epoch. The reading is advanced with the monotonic timer. */
static int64_t rtc_ms_at_boot, rtc_taken_us;
static int rtc_reason;
static void rtc_capture(void)
{
    struct timeval tv;
    gettimeofday(&tv, NULL);
    int64_t ms = (int64_t)tv.tv_sec * 1000 + tv.tv_usec / 1000;
    rtc_taken_us = esp_timer_get_time();
    rtc_reason = (int)esp_reset_reason();
    bool soft = rtc_reason == ESP_RST_SW || rtc_reason == ESP_RST_PANIC || rtc_reason == ESP_RST_INT_WDT ||
                rtc_reason == ESP_RST_TASK_WDT || rtc_reason == ESP_RST_WDT;
    rtc_ms_at_boot = soft && ms >= BUILD_FLOOR_MS ? ms : 0;
    printf("SG90 {\"event\":\"rtc\",\"reset_reason\":%d,\"kept\":%s}\n", rtc_reason, rtc_ms_at_boot ? "true" : "false");
}
static int64_t rtc_now_ms(void)
{
    return rtc_ms_at_boot ? rtc_ms_at_boot + (esp_timer_get_time() - rtc_taken_us) / 1000 : 0;
}

static int run(void)
{
    state = xEventGroupCreate();
    if (!state) return 2;
    if (esp_netif_init() != ESP_OK) return 3;
    if (esp_event_loop_create_default() != ESP_OK) return 4;
    if (esp_event_handler_instance_register(ETH_EVENT, ESP_EVENT_ANY_ID, event, NULL, NULL) != ESP_OK ||
        esp_event_handler_instance_register(IP_EVENT, ESP_EVENT_ANY_ID, event, NULL, NULL) != ESP_OK) return 5;
    if (network_resolver_test() != 0) return 25;
    int level = radio_off();
    printf("SG88 {\"event\":\"radio\",\"wifi_linked\":false,\"c6_enable_gpio\":%d,\"c6_enable_level\":%d}\n",
           C6_ENABLE_GPIO, level);
    if (level != 0) return 26;
    if (uart_driver_install(UART_NUM_0, 512, 0, 0, NULL, 0) != ESP_OK) return 13;
    int64_t lab_ms = 0;
    unsigned mode = 0;
    int rc = provision(&lab_ms, &mode);
    if (rc) return rc;
    int64_t received = esp_timer_get_time();
    printf("SG90 {\"event\":\"record\",\"mode\":%u,\"lab_start\":%s}\n", mode & 0x7f, lab_ms ? "true" : "false");
    rc = ethernet_up();
    if (rc) return rc;
    EventBits_t bits = xEventGroupWaitBits(state, GOT_IP, pdFALSE, pdFALSE, pdMS_TO_TICKS(30000));
    if (!(bits & GOT_IP)) { netcount_row("no_ip"); return 18; }
    lab_event("eth_ip_us", esp_timer_get_time() - received);
    netcount_row("ip");
    lab_phase(2, 0);
    if (lab_ms) lab_ms += (esp_timer_get_time() - received) / 1000;
    if (flash_owner_start(true) != 0) return 64;
    /* Tor's threads take their stacks from PSRAM (#080). */
    esp_pthread_cfg_t threads = esp_pthread_get_default_config();
    threads.inherit_cfg = true;
    threads.stack_alloc_caps = MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT;
    if (esp_pthread_set_cfg(&threads) != ESP_OK) return 63;
    rc = tor_live(lab_ms, rtc_now_ms(), mode);
    netcount_row("final");
    printf("SG88 {\"event\":\"link_summary\",\"downs\":%u,\"ip_gains\":%u}\n", atomic_load(&link_downs), atomic_load(&ip_gains));
    return rc;
}

void app_main(void)
{
    esp_chip_info_t chip;
    esp_chip_info(&chip);
    uint32_t flash_bytes = 0;
    ESP_ERROR_CHECK(esp_flash_get_physical_size(NULL, &flash_bytes));
    const esp_app_desc_t *app = esp_app_get_description();
    printf("SG27 {\"event\":\"reset_reason\",\"code\":%d}\n", (int)esp_reset_reason());
    rtc_capture();
    printf("SG27 {\"event\":\"boot\",\"experiment\":\"090\",\"board\":\"waveshare-p4-poe\",\"uplink\":\"ethernet\",\"profile\":\"%c\",\"elf_sha256\":\"",
           lab_profile());
    for (unsigned i = 0; i < sizeof(app->app_elf_sha256); ++i) printf("%02x", app->app_elf_sha256[i]);
    printf("\",\"flash_bytes\":%" PRIu32 ",\"psram_bytes\":%zu,\"cpu_hz\":%d,\"cores\":%d,\"revision\":%u,\"tick_hz\":%d}\n",
           flash_bytes, esp_psram_get_size(), esp_clk_cpu_freq(), chip.cores, chip.revision, CONFIG_FREERTOS_HZ);
    ESP_ERROR_CHECK(heap_caps_register_failed_alloc_callback(failed));
    platform_entropy_init();
    lab_event("entropy_ready", platform_entropy_ready());
    esp_timer_handle_t timer;
    esp_timer_create_args_t args = {.callback = deadline, .name = "lab-deadline"};
    ESP_ERROR_CHECK(esp_timer_create(&args, &timer));
    ESP_ERROR_CHECK(esp_timer_start_once(timer, 300ull * 60 * 1000000));
    esp_pthread_cfg_t cfg = esp_pthread_get_default_config();
    cfg.pin_to_core = 1;
    cfg.stack_alloc_caps = caps[0];
    ESP_ERROR_CHECK(esp_pthread_set_cfg(&cfg));
    lab_phase(1, 0);
    const size_t board_bytes = 32 * 1024 * 1024;
    int rc = flash_bytes == board_bytes && esp_psram_get_size() == board_bytes && chip.cores == 2 ? run() : -1;
    ESP_ERROR_CHECK(esp_timer_stop(timer));
    lab_phase(6, 0);
    unsigned errors = lab_alloc_failures();
    /* #090 D4: rc 100 asks for a soft reset after the run (power stays on). */
    bool soft_reset = rc == 100;
    if (soft_reset) rc = 0;
    printf("SG27 {\"event\":\"result\",\"status\":\"%s\",\"rc\":%d,\"alloc_fail\":%u,\"storage_calls\":%u}\n",
           rc == 0 && errors == 0 && platform_storage_calls() == 0 ? "PASS" : "FAIL", rc, errors, platform_storage_calls());
    if (soft_reset) {
        puts("SG90 {\"event\":\"soft_reset\"}");
        fflush(stdout);
        vTaskDelay(pdMS_TO_TICKS(200));
        esp_restart();
    }
}
