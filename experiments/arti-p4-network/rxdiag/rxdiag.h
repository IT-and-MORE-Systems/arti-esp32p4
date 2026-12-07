#pragma once
#include <stddef.h>
#include <stdint.h>
#include <stdbool.h>

enum rx_stage {
    RX_ARM=1, RX_BIND, RX_SDIO_FRAME, RX_SDIO_QUEUE, RX_SDIO_COPY_FAIL, RX_CALLBACK,
    RX_SDIO_INVALID, RX_SDIO_CHECKSUM, RX_SDIO_STAGING, RX_NETIF, RX_PBUF, RX_INPUT,
    RX_TCP_HEADER, RX_TCP_CHECKSUM, RX_TCP_LENGTH, RX_PCB, RX_WINDOW, RX_ACCEPT,
    RX_NATIVE, RX_ENQUEUE, RX_CONSUME, RX_RESULT, RX_POLL, RX_SDIO_NOCB, RX_CHECK_MODE, RX_SDIO_SEGMENT, RX_NETIF_SEGMENT
};
void rx64_arm(const uint8_t peer[6], uint32_t local_ip);
void rx64_bind(uint32_t peer_ip, unsigned peer_port, uint32_t local_ip, unsigned local_port);
bool rx64_tuple(const void *src, unsigned sport, const void *dst, unsigned dport);
bool rx64_frame(const void *data, size_t len, unsigned stage, int *payload);
void rx64_note(unsigned stage, int a, int b);
void rx64_native(int n); /* -1 would block, -2 other error, 0 EOF, >0 bytes */
void rx64_dump(void);
