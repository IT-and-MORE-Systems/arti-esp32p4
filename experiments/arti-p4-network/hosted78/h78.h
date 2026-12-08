/* #078 Hosted SDIO receive counters. Shared by the overlaid Hosted sources,
 * the image's emitter and the host seam. Plain integers only. */
#pragma once
#include <stdint.h>

struct h78_init {
    uint32_t tlv_seen;      /* EH_PRIV_TRANS_SDIO_MODE present in the INIT event */
    uint32_t cp_mode;       /* its value, or 0 when absent (the pinned default) */
    uint32_t tx_q;          /* EH_PRIV_TX_Q_SIZE, 0 when absent */
    uint32_t sw_aggr;       /* SW_AGGR negotiated */
    uint32_t target;        /* staging target passed to the bus, 0 = dynamic */
    uint32_t fixed;         /* 1 in the corrected variant */
};

struct h78_stats {
    uint32_t skipped;       /* reads abandoned because no staging buffer fit */
    uint32_t first_skip;    /* length of the first abandoned read */
    uint32_t largest;       /* largest pending length offered by the CP */
    uint32_t read_fail;     /* failed CMD53 data reads */
    uint32_t discarded;     /* corrected variant: oversize reads drained and dropped */
    uint32_t alloc_fail;    /* staging allocations that failed */
    uint32_t rx_reads;      /* completed data reads */
    uint32_t rx_frames;     /* frames handed to the RX queue */
    uint32_t multi;         /* reads that carried more than one frame */
    uint32_t tx_ok;         /* frames written to the CP */
    uint32_t tx_nocredit;   /* frames dropped for lack of CP buffers */
    uint32_t tx_fail;       /* failed CMD53 writes */
    uint32_t tx_after_skip; /* frames written after the first abandoned read */
};

void h78_init_info(struct h78_init *out);
void h78_sdio_stats(struct h78_stats *out);
