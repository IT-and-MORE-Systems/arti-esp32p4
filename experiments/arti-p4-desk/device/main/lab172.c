/* lab172.c - #172 lab: opens through the transport as the core makes them, each on a
 * task of its own, only opened and closed (no byte is sent).
 *
 * Console "xopen SLOT PORT TIMEOUT_MS HOST": SLOT 0 to 7 is also the isolation (its own
 *   relay identity: another slot, another circuit). The stream stays open in its slot.
 * Console "xclose SLOT" (8: all), "xlist": the open slots.
 * Rows SG172 {"event":"xopen",...}: no host and no port; the circuit is in the
 * transport's own stream_open row. "xlist" also gives the leak counters.
 */
#include <inttypes.h>
#include <stdbool.h>
#include <stdio.h>
#include <string.h>
#include "esp_heap_caps.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/idf_additions.h"
#include "freertos/task.h"
#include "sg_transport.h"
#include "simplego_tor.h"
#include "simplego_tor_status.h"

#define SLOTS 8
static sg_stream_t *volatile s_stream[SLOTS];
static volatile bool s_busy[SLOTS];
static struct { char host[128]; uint16_t port; uint32_t timeout_ms; } s_ask[SLOTS];

static void open_task(void *arg)
{
    int i = (int)(intptr_t)arg;
    sg_stream_opts_t o = { .connect_timeout_ms = s_ask[i].timeout_ms };
    uint8_t id[SG_RELAY_ID_LEN];
    memset(id, 0xA0 + i, sizeof id);
    sg_stream_isolation_init(&o.isolation, id, SG_PURPOSE_MAIN, -1, 0);
    sg_stream_t *s = NULL;
    int64_t t = esp_timer_get_time();
    int rc = simplego_tor_transport()->open(s_ask[i].host, s_ask[i].port, &o, &s);
    memset(s_ask[i].host, 0, sizeof s_ask[i].host);
    s_stream[i] = s;
    printf("SG172 {\"event\":\"xopen\",\"slot\":%d,\"rc\":%d,\"open\":%d,\"ms\":%" PRId64 ",\"at\":%" PRId64 "}\n", i, rc, s != NULL,
           (esp_timer_get_time() - t) / 1000, t / 1000);
    s_busy[i] = false;
    vTaskDeleteWithCaps(NULL);
}

static void list(void)
{
    sg_tor_status_public_t p;
    simplego_tor_status_public(&p);
    unsigned n = 0, w = 0, live = 0;
    uint8_t b;
    for (int i = 0; i < SLOTS; i++) {
        sg_stream_t *s = s_stream[i];
        n += s != NULL; w += s_busy[i];
        if (s) { int rc = simplego_tor_transport()->read(s, &b, 1, 0); live += rc == SG_STREAM_TIMEOUT || rc == 1; }   /* the relay has not ended it */
    }
    printf("SG172 {\"event\":\"xlist\",\"open\":%u,\"live\":%u,\"waiting\":%u,\"exit_path\":%u,\"leak_direct_tcp\":%" PRIu32 ",\"leak_dns\":%" PRIu32
           ",\"leak_udp\":%" PRIu32 "}\n", n, live, w, p.exit_path, p.leak_direct_tcp, p.leak_dns, p.leak_udp);
}

bool lab172_line(const char *line)
{
    int slot; unsigned port, ms; char host[128];
    if (strcmp(line, "xlist") == 0) { list(); return true; }
    if (sscanf(line, "xclose %d", &slot) == 1) {
        for (int i = 0; i < SLOTS; i++) if (i == slot || slot == SLOTS) {
            sg_stream_t *s = s_stream[i];
            s_stream[i] = NULL;
            simplego_tor_transport()->close(s);
        }
        list();
        return true;
    }
    if (sscanf(line, "xopen %d %u %u %127s", &slot, &port, &ms, host) != 4) return false;
    if (slot < 0 || slot >= SLOTS || s_busy[slot] || s_stream[slot] || port > 65535) { printf("SG172 {\"event\":\"xopen_refused\",\"slot\":%d}\n", slot); return true; }
    strcpy(s_ask[slot].host, host); s_ask[slot].port = (uint16_t)port; s_ask[slot].timeout_ms = ms;
    memset(host, 0, sizeof host);
    s_busy[slot] = true;
    if (xTaskCreateWithCaps(open_task, "xopen", 24 * 1024, (void *)(intptr_t)slot, 5, NULL, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT) != pdPASS) {
        s_busy[slot] = false;
        printf("SG172 {\"event\":\"xopen_refused\",\"slot\":%d}\n", slot);
    }
    return true;
}
