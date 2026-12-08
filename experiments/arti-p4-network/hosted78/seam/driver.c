/* #078 host seam: drive the real sdio_read_task of one generated variant
 * against a simulated ESP SDIO slave.
 *
 * The slave keeps a byte stream. Its packet-length register is the
 * cumulative count of queued bytes (mod 2^20); a CMD53 read at
 * END_ADDR - data_left returns the next bytes of the stream and pads a
 * block-rounded tail with zeros. Queuing raises NEW_PACKET until the host
 * clears it. The drain task is replaced by a synchronous drain before each
 * interrupt wait. One scenario per process, so every static starts clean.
 *
 * Output: one JSON line with the INIT record, the counters and the frames
 * delivered to the RX queue in order. */
#include <stdlib.h>
#include "eh_host_bus_sdio.c"
#include "h78.h"

extern int eh_host_mcu_transport_process_init_event(const uint8_t *evt_buf, uint16_t len);
extern size_t seam_live_allocations;
extern int seam_failure_events;

static uint8_t stream[1u << 20];
static uint32_t produced, consumed;
static int raised;
static uint16_t delivered[256];
static unsigned ndelivered, step, nsteps, wrong_bytes;
static const uint16_t (*plan)[40];
static uint16_t seq;

static void queue_frame(uint16_t payload)
{
	struct esp_payload_header h = {0};
	h.if_type = ESP_STA_IF;
	h.len = payload;
	h.offset = sizeof(h);
	h.seq_num = seq;
	memcpy(stream + produced, &h, sizeof(h));
	for (uint16_t i = 0; i < payload; i++)
		stream[produced + sizeof(h) + i] = (uint8_t)(seq + i);
	produced += sizeof(h) + payload;
	seq++;
	raised = 1;
}

/* Replaces sdio_data_to_rx_buf_task: drain every published slot. */
static void drain(void)
{
	while (double_buf.count > 0) {
		int slot = double_buf.tail;
		sdio_rx_push_data_to_queue(double_buf.buffer[slot].buf, double_buf.buffer[slot].data_len);
		double_buf.tail = (slot + 1) % EH_HOST_PORT_SDIO_RX_STAGING_SLOTS;
		double_buf.count--;
	}
}

eh_host_port_err_t eh_host_port_queue_send(eh_host_port_queue_t *q, const void *item, uint32_t t)
{
	const interface_buffer_handle_t *h = item;
	(void)q; (void)t;
	if (ndelivered < 256)
		delivered[ndelivered] = h->payload_len;
	ndelivered++;
	for (uint16_t i = 0; i < h->payload_len; i++)
		if (h->payload[i] != (uint8_t)(h->seq_num + i))
			wrong_bytes++;
	h->free_buf_handle(h->priv_buffer_handle);
	return EH_HOST_PORT_OK;
}

int eh_host_port_sdio_wait_slave_intr(void *ctx, uint32_t ticks)
{
	(void)ctx; (void)ticks;
	drain();
	if (step < nsteps) {
		for (unsigned i = 0; plan[step][i]; i++)
			queue_frame(plan[step][i]);
		step++;
	}
	if (raised)
		return ESP_OK;
	s_running = 0;            /* nothing left: end the read loop */
	return ESP_ERR_TIMEOUT;
}

int eh_host_port_sdio_read_reg(void *ctx, uint32_t reg, uint8_t *data, uint16_t size, bool lock)
{
	(void)ctx; (void)lock;
	memset(data, 0, size);
	uint32_t intr = raised ? EH_SET_BIT(SDIO_INT_NEW_PACKET) : 0;
	uint32_t len = produced & ESP_SLAVE_LEN_MASK;
	if (reg == ESP_SLAVE_INT_RAW_REG) {
		memcpy(data + INT_RAW_INDEX, &intr, 4);
		if (size >= PACKET_LEN_INDEX + 4)
			memcpy(data + PACKET_LEN_INDEX, &len, 4);
	} else if (reg == ESP_SLAVE_PACKET_LEN_REG) {
		memcpy(data, &len, 4);
	} else if (reg == ESP_SLAVE_TOKEN_RDATA) {
		uint32_t credits = (uint32_t)20 << 16;
		memcpy(data, &credits, 4);
	}
	return 0;
}

int eh_host_port_sdio_write_reg(void *ctx, uint32_t reg, uint8_t *data, uint16_t size, bool lock)
{
	(void)ctx; (void)size; (void)lock;
	if (reg == ESP_SLAVE_INT_CLR_REG) {
		uint32_t clear;
		memcpy(&clear, data, 4);
		if (clear & EH_SET_BIT(SDIO_INT_NEW_PACKET))
			raised = 0;
	}
	return 0;
}

int eh_host_port_sdio_read_block(void *ctx, uint32_t addr, uint8_t *data, uint16_t size, bool lock)
{
	(void)ctx; (void)lock;
	uint32_t data_left = ESP_SLAVE_CMD53_END_ADDR - addr;
	uint32_t n = size < data_left ? size : data_left;
	if (consumed + n > produced)
		abort();              /* the host read past what the slave queued */
	memset(data, 0, size);
	memcpy(data, stream + consumed, n);
	consumed += n;
	return 0;
}

int eh_host_port_sdio_write_block(void *ctx, uint32_t addr, uint8_t *data, uint16_t size, bool lock)
{
	(void)ctx; (void)addr; (void)data; (void)size; (void)lock;
	return 0;
}

/* INIT TLVs: chip id C6 and capabilities 0x0d, as the installed C6 reported
 * them; optionally SDIO mode and TX queue size. */
static uint16_t init_event(uint8_t *buf, int mode, int tx_q)
{
	uint16_t n = 0;
	buf[n++] = EH_PRIV_FIRMWARE_CHIP_ID; buf[n++] = 1; buf[n++] = EH_PRIV_FIRMWARE_CHIP_ESP32C6;
	buf[n++] = EH_PRIV_CAPABILITY; buf[n++] = 1; buf[n++] = 0x0d;
	if (mode >= 0) { buf[n++] = EH_PRIV_TRANS_SDIO_MODE; buf[n++] = 1; buf[n++] = (uint8_t)mode; }
	if (tx_q >= 0) { buf[n++] = EH_PRIV_TX_Q_SIZE; buf[n++] = 1; buf[n++] = (uint8_t)tx_q; }
	return n;
}

/* Payload sizes per interrupt, 0-terminated. 1,494 + 12 = 1,506 bytes: a
 * full Ethernet frame with 1,440 TCP payload bytes. 91 + 12 = 103 bytes: the
 * 37-byte segment. Together 1,609 bytes, one read. */
static const uint16_t together[][40] = {{1494, 91}, {88}, {88}};
static const uint16_t single[][40] = {{1494}, {91}, {88}};
static const uint16_t oversize[][40] = {
	{1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494,
	 1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494, 1494},
	{88}, {88}};

int main(int argc, char **argv)
{
	uint8_t evt[16];
	int mode = -1, tx_q = -1;
	const char *name = argc > 1 ? argv[1] : "";
	if (!strcmp(name, "missing-tlv-1609")) { plan = together; nsteps = 3; }
	else if (!strcmp(name, "missing-tlv-single")) { plan = single; nsteps = 3; }
	else if (!strcmp(name, "missing-tlv-oversize")) { plan = oversize; nsteps = 3; }
	else if (!strcmp(name, "streaming-tlv-1609")) { plan = together; nsteps = 3; mode = 1; tx_q = 20; }
	else if (!strcmp(name, "packet-tlv-1609")) { plan = together; nsteps = 3; mode = 0; tx_q = 20; }
	else return 2;

	if (eh_host_mcu_transport_process_init_event(evt, init_event(evt, mode, tx_q)) != 0)
		return 3;
	sdio_handle = &produced;
	s_running = 1;
	for (int i = 0; i < MAX_PRIORITY_QUEUES; i++)
		from_slave_queue[i] = (eh_host_port_queue_t *)&produced;
	sem_from_slave_queue = (eh_host_port_sem_t *)&produced;
	sdio_read_task(NULL);
	drain();

	struct h78_init in;
	struct h78_stats s;
	h78_init_info(&in);
	h78_sdio_stats(&s);
	printf("{\"scenario\":\"%s\",\"fixed\":%u,\"tlv_seen\":%u,\"cp_mode\":%u,\"tx_q\":%u,\"target\":%u,"
	       "\"queued_bytes\":%u,\"read_bytes\":%u,\"byte_count\":%u,"
	       "\"skipped\":%u,\"first_skip\":%u,\"largest\":%u,\"discarded\":%u,\"alloc_fail\":%u,"
	       "\"read_fail\":%u,\"rx_reads\":%u,\"rx_frames\":%u,\"multi\":%u,\"wrong_bytes\":%u,"
	       "\"failure_events\":%d,\"frames\":[",
	       name, in.fixed, in.tlv_seen, in.cp_mode, in.tx_q, in.target,
	       produced, consumed, sdio_rx_byte_count,
	       s.skipped, s.first_skip, s.largest, s.discarded, s.alloc_fail,
	       s.read_fail, s.rx_reads, s.rx_frames, s.multi, wrong_bytes, seam_failure_events);
	for (unsigned i = 0; i < ndelivered && i < 256; i++)
		printf("%s%u", i ? "," : "", delivered[i]);
	printf("]}\n");
	return 0;
}
