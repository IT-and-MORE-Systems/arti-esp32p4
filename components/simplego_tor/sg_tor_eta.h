/* sg_tor_eta.h - internal: the estimate to READY from progress (#133, sg_tor_eta.c). Not a public header of the
 * component's API (no simplego_ prefix); the public call is simplego_tor_status_eta() in simplego_tor_status.h.
 * SPDX-License-Identifier: AGPL-3.0 */
#pragma once
#include <stdint.h>
/* Seconds to READY. table_ds: the phase's measured time to READY (0.1 s); next_ds: the next phase's; in_ms: time
 * in the phase; done/total: the phase's progress (total <= 0: none). Out: uncertain (1: an overrun or an early
 * rate), by_progress (1: from the rate), permille (progress, 0xFFFF: none). */
uint16_t sgtor_eta_calc(uint16_t table_ds, uint16_t next_ds, uint32_t in_ms, int32_t done, int32_t total,
                        uint8_t *uncertain, uint8_t *by_progress, uint16_t *permille);
