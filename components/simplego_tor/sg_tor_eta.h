/* sg_tor_eta.h - internal: the estimate to READY from progress (#133, sg_tor_eta.c). Not a public header of the
 * component's API (no simplego_ prefix); the public call is simplego_tor_status_eta() in simplego_tor_status.h.
 * SPDX-License-Identifier: AGPL-3.0 */
#pragma once
#include <stdbool.h>
#include <stdint.h>
#include "simplego_tor_status.h"
/* #135: the measured phase times to READY (0.1 s, per SG_TOR_PHASE_*; 0: none): warm (#105) or cold under load (#134). */
const uint16_t *sgtor_eta_table(bool warm);
/* Seconds to READY. table_ds: the phase's measured time to READY (0.1 s); next_ds: the next phase's; in_ms: time
 * in the phase; done/total: the phase's progress (total <= 0: none). Out: uncertain (1: an overrun or an early
 * rate), by_progress (1: from the rate), permille (progress, 0xFFFF: none). */
/* #135 flags: the phase's progress figure may run ahead of the phase (the consensus phase's channel bytes,
 * other streams included): the rest is never below the time rest. */
#define SGTOR_ETA_RATE_FLOOR 1u
uint16_t sgtor_eta_calc(uint16_t table_ds, uint16_t next_ds, uint32_t in_ms, int32_t done, int32_t total,
                        uint8_t flags, uint8_t *uncertain, uint8_t *by_progress, uint16_t *permille);
