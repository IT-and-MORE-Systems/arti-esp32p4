/* #078: write the Hosted SDIO counters as allowlisted SG27 integer events.
 * Stage 0 follows the Hosted INIT event, 1 and 2 follow each channel leg,
 * 3 precedes teardown. */
#include <stdint.h>
#include "h78.h"

extern void lab_event(const char *, int64_t);

void h78_emit(unsigned stage)
{
    struct h78_stats s;
    if (stage == 0) {
        struct h78_init i;
        h78_init_info(&i);
        lab_event("h78_fixed", i.fixed);
        lab_event("h78_tlv_seen", i.tlv_seen);
        lab_event("h78_cp_mode", i.cp_mode);
        lab_event("h78_tx_q", i.tx_q);
        lab_event("h78_sw_aggr", i.sw_aggr);
        lab_event("h78_target", i.target);
    }
    h78_sdio_stats(&s);
    lab_event("h78_stage", stage);
    lab_event("h78_skipped", s.skipped);
    lab_event("h78_first_skip", s.first_skip);
    lab_event("h78_largest", s.largest);
    lab_event("h78_read_fail", s.read_fail);
    lab_event("h78_discarded", s.discarded);
    lab_event("h78_alloc_fail", s.alloc_fail);
    lab_event("h78_rx_reads", s.rx_reads);
    lab_event("h78_rx_frames", s.rx_frames);
    lab_event("h78_multi", s.multi);
    lab_event("h78_tx_ok", s.tx_ok);
    lab_event("h78_tx_nocredit", s.tx_nocredit);
    lab_event("h78_tx_fail", s.tx_fail);
    lab_event("h78_tx_after_skip", s.tx_after_skip);
}
