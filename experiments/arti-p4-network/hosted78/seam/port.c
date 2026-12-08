/* #078 host seam: inert port, frame and transport neighbours of the two
 * Hosted SDIO TUs. The SDIO card itself is simulated in driver.c. */
#include <stdlib.h>
#include "seam.h"
#include "eh_host_port_err.h"
#include "eh_host_port_sync.h"
#include "eh_host_port_task.h"
#include "eh_host_port_dma.h"
#include "eh_common_header.h"
#include "eh_common_interface.h"
#include "eh_host_port_master_config.h"
#include "eh_host_mcu_transport.h"
#include "eh_host_mcu_transport_priv.h"
#include "eh_host_mcu_transport_state.h"
#include "eh_host_transport_config.h"
#include "eh_host_port_gpio.h"
#include "eh_host_mcu_transport_channels.h"
#include "eh_frame.h"

void assert(int ok) { if (!ok) abort(); }
esp_event_base_t const EH_HOST_EVENT = "EH_HOST_EVENT";
int seam_failure_events;
esp_err_t esp_event_post(esp_event_base_t base, int32_t id, const void *data, size_t size, uint32_t ticks)
{
    (void)base; (void)id; (void)data; (void)size; (void)ticks;
    seam_failure_events++;
    return ESP_OK;
}
eh_host_channel_t *chan_arr[ESP_MAX_IF];
volatile uint32_t wifi_tx_throttling;

size_t seam_live_allocations;
void *eh_host_port_dma_alloc(size_t n) { seam_live_allocations++; return calloc(1, n); }
void *eh_host_port_dma_alloc_aligned(size_t n, size_t alignment) { (void)alignment; return eh_host_port_dma_alloc(n); }
void eh_host_port_dma_free(void *p) { if (p) { seam_live_allocations--; free(p); } }

static int token;
eh_host_port_mutex_t *eh_host_port_mutex_create(void) { return (eh_host_port_mutex_t *)&token; }
void eh_host_port_mutex_destroy(eh_host_port_mutex_t *m) { (void)m; }
void eh_host_port_mutex_lock(eh_host_port_mutex_t *m) { (void)m; }
void eh_host_port_mutex_unlock(eh_host_port_mutex_t *m) { (void)m; }
eh_host_port_queue_t *eh_host_port_queue_create(uint32_t depth, size_t item_size) { (void)depth; (void)item_size; return (eh_host_port_queue_t *)&token; }
void eh_host_port_queue_destroy(eh_host_port_queue_t *q) { (void)q; }
eh_host_port_err_t eh_host_port_queue_peek(eh_host_port_queue_t *q, void *o, uint32_t t) { (void)q; (void)o; (void)t; return EH_HOST_PORT_ERR_TIMEOUT; }
eh_host_port_err_t eh_host_port_queue_receive(eh_host_port_queue_t *q, void *o, uint32_t t) { (void)q; (void)o; (void)t; return EH_HOST_PORT_ERR_TIMEOUT; }
eh_host_port_sem_t *eh_host_port_sem_create(void) { return (eh_host_port_sem_t *)&token; }
eh_host_port_sem_t *eh_host_port_sem_create_counting(uint32_t max_count) { (void)max_count; return (eh_host_port_sem_t *)&token; }
void eh_host_port_sem_destroy(eh_host_port_sem_t *s) { (void)s; }
eh_host_port_err_t eh_host_port_sem_post(eh_host_port_sem_t *s) { (void)s; return EH_HOST_PORT_OK; }
eh_host_port_err_t eh_host_port_sem_try_wait(eh_host_port_sem_t *s) { (void)s; return EH_HOST_PORT_ERR_TIMEOUT; }
eh_host_port_err_t eh_host_port_sem_wait_ms(eh_host_port_sem_t *s, uint32_t t) { (void)s; (void)t; return EH_HOST_PORT_ERR_TIMEOUT; }
eh_host_port_err_t eh_host_port_task_cancel(eh_host_port_task_t *task) { (void)task; return EH_HOST_PORT_OK; }
eh_host_port_err_t eh_host_port_task_create(const eh_host_port_task_create_cfg_t *cfg, eh_host_port_task_t **out) { (void)cfg; (void)out; return EH_HOST_PORT_OK; }
void eh_host_port_task_delay_ms(uint32_t ms) { (void)ms; }
void eh_host_port_task_delay_us(uint32_t us) { (void)us; }
eh_host_port_err_t eh_host_port_task_destroy(eh_host_port_task_t *task) { (void)task; return EH_HOST_PORT_OK; }
eh_host_port_err_t eh_host_port_task_join(eh_host_port_task_t *task) { (void)task; return EH_HOST_PORT_OK; }
eh_host_port_err_t eh_host_port_reset_slave(void) { return EH_HOST_PORT_OK; }
int eh_host_port_sdio_card_deinit(void *ctx) { (void)ctx; return 0; }
int eh_host_port_sdio_card_init(void *ctx, bool show) { (void)ctx; (void)show; return 0; }
int eh_host_port_sdio_deinit(void *ctx) { (void)ctx; return 0; }
void *eh_host_port_sdio_init(void) { return &token; }

void eh_host_raw_tp_update_rx_len(const uint8_t *p, uint16_t n) { (void)p; (void)n; }
eh_host_transport_err_t eh_host_sdio_get_config(struct eh_host_sdio_config **config) { (void)config; return 0; }
void eh_host_transport_aux_rx(uint8_t t, const uint8_t *p, uint16_t n) { (void)t; (void)p; (void)n; }
eh_host_transport_err_t eh_host_transport_get_reset_config(eh_gpio_pin_t *pin) { (void)pin; return 0; }
void eh_host_mcu_hci_rx_deliver(const uint8_t *f, uint16_t n) { (void)f; (void)n; }
uint16_t eh_host_mcu_hci_tx_pack(struct esp_payload_header *h, uint8_t *p, const uint8_t *s, uint16_t n) { (void)h; (void)p; (void)s; return n; }
void eh_host_mcu_transport_dispatch_frame(const interface_buffer_handle_t *h) { (void)h; }
int eh_host_mcu_transport_state_is_rx_ready(void) { return 1; }
int eh_host_mcu_transport_state_is_tx_ready(void) { return 1; }
void eh_host_mcu_transport_state_set(eh_host_mcu_transport_state_t state) { (void)state; }
uint16_t eh_frame_checksum(const uint8_t *buf, uint16_t len) { (void)buf; (void)len; return 0; }
int eh_frame_checksum_enabled(void) { return 0; }
void eh_frame_deinit(void) { }
esp_err_t eh_frame_init(const eh_frame_cfg_t *cfg) { (void)cfg; return ESP_OK; }
void eh_frame_set_checksum_enabled(int enabled) { (void)enabled; }
