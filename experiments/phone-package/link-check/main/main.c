/* #105 (BUILD ONLY): the Tor package linked as SimpleGo Phone would link it.
 *
 * The calls in the order of docs/integration-phone.md: Wi-Fi through the
 * ESP32-C6 (esp_hosted) reports its link and address to Tor, and Tor starts
 * behind the locked start screen, which
 * reads the PUBLIC status v2. This image is built to prove that the package
 * links with the Phone's chip, PSRAM, TCP and partition settings; it is not
 * run (the desk board is an ESP32-P4 v1.3, this build needs v3).
 *
 * Copyright (C) 2026 Sascha Dämgen, IT & MORE Systems
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdio.h>
#include "esp_event.h"
#include "esp_netif.h"
#include "esp_wifi.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"
#include "nvs_flash.h"
#include "simplego_core.h"
#include "simplego_tor.h"
#include "simplego_tor_start.h"
#include "simplego_tor_status.h"

static void on_net(void *arg, esp_event_base_t base, int32_t id, void *data)
{
    (void)arg; (void)data;
    if (base == WIFI_EVENT && id == WIFI_EVENT_STA_CONNECTED) {
        simplego_tor_status_link(true, SG_TOR_LINK_WIFI);
    } else if (base == WIFI_EVENT && id == WIFI_EVENT_STA_DISCONNECTED) {
        simplego_tor_status_link(false, SG_TOR_LINK_WIFI);
        simplego_tor_network_changed(false);
    } else if (base == IP_EVENT && id == IP_EVENT_STA_GOT_IP) {
        simplego_tor_network_changed(true);
    }
}

void app_main(void)
{
    ESP_ERROR_CHECK(nvs_flash_init());
    ESP_ERROR_CHECK(esp_netif_init());
    ESP_ERROR_CHECK(esp_event_loop_create_default());
    esp_netif_create_default_wifi_sta();
    wifi_init_config_t cfg = WIFI_INIT_CONFIG_DEFAULT();
    ESP_ERROR_CHECK(esp_wifi_init(&cfg));
    esp_event_handler_register(WIFI_EVENT, ESP_EVENT_ANY_ID, on_net, NULL);
    esp_event_handler_register(IP_EVENT, IP_EVENT_STA_GOT_IP, on_net, NULL);
    ESP_ERROR_CHECK(esp_wifi_set_mode(WIFI_MODE_STA));
    ESP_ERROR_CHECK(esp_wifi_start());

    /* Before simplego_core_init (simplego_tor.h). */
    simplego_tor_init();
    simplego_core_register_tor_transport(simplego_tor_transport());
    simplego_tor_status_init();
    /* #172: exits are on by default; a user setting can switch them off, before a start or at run time. */
    simplego_tor_set_exits(true);
    simplego_tor_need_t need;
    if (simplego_tor_need(SG_TOR_NEED_WARM, false, &need) == ESP_OK) printf("tor need known\n");
    /* After the unlock: the start (p4_tor_begin on the Phone). */
    simplego_tor_start();
    for (;;) {
        sg_tor_status_public_v2_t st;
        simplego_tor_status_public_v2(&st);
        printf("tor %s %u%% eta %u s\n", simplego_tor_phase_name((sg_tor_phase_t)st.phase), st.progress, st.eta_s);
        if (st.tor_ready) break;
        vTaskDelay(pdMS_TO_TICKS(1000));
    }
    /* A lock: stop, wait until nothing of Tor runs, wipe. */
    simplego_tor_stopped_t left;
    simplego_tor_stop(400);
    while (simplego_tor_stopped(&left) != ESP_OK) vTaskDelay(pdMS_TO_TICKS(50));
    simplego_tor_region_wipe_t wiped;
    if (simplego_tor_region_wipe(&wiped) == ESP_OK) printf("tor memory wiped\n");
}
