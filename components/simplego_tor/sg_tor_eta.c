/**
 * sg_tor_eta.c - the estimate to READY revised from real progress (#133)
 *
 * Pure arithmetic (no ESP-IDF call), so that the host tests compile it as it
 * is (test/host_eta). sg_tor_status.c gives it the phase's measured time to
 * READY (the tables of #105), the next phase's, the time already spent in the
 * phase and, where Tor reports it, the phase's progress:
 *   DIR_CONSENSUS   kilobytes received by Tor's channels since the phase began
 *                   against the expected compressed consensus (#110: 758,951 B)
 *   DIR_CERTS,      done against total (certificates; microdescriptors fetched
 *   DIR_MICRODESCS  against needed: Arti's own bootstrap counts)
 * With progress p (5 % or more, after 3 s in the phase) the phase's rest is the
 * rate so far: elapsed * (1 - p) / p. Without it, the table's rest; once the
 * phase runs past its measured time, the rest is half the time spent so far
 * (it grows with the overrun) and the estimate is marked uncertain. The
 * estimate is never left standing: it moves with time or with progress.
 *
 * Copyright (C) 2026 Sascha Dämgen, IT & MORE Systems
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdint.h>
#include "sg_tor_eta.h"

uint16_t sgtor_eta_calc(uint16_t table_ds, uint16_t next_ds, uint32_t in_ms, int32_t done, int32_t total,
                        uint8_t *uncertain, uint8_t *by_progress, uint16_t *permille)
{
    *uncertain = 0;
    *by_progress = 0;
    *permille = 0xFFFF;
    if (next_ds > table_ds) next_ds = table_ds;
    uint32_t in_ds = in_ms / 100u;
    uint32_t phase_ds = (uint32_t)table_ds - next_ds;   /* the phase's own measured time */
    uint32_t rest_ds;
    if (total > 0 && done >= 0) {
        uint32_t pm = (uint64_t)(done > total ? total : done) * 1000u / (uint32_t)total;
        *permille = (uint16_t)pm;
        if (pm >= 1000u) {
            rest_ds = 0;
            *by_progress = 1;
        } else if (pm >= 50u && in_ms >= 3000u) {
            rest_ds = (uint32_t)((uint64_t)in_ds * (1000u - pm) / pm);
            *by_progress = 1;
            if (pm < 200u) *uncertain = 1;   /* an early rate */
        } else {
            rest_ds = in_ds < phase_ds ? phase_ds - in_ds : in_ds / 2u;
            *uncertain = 1;
        }
    } else if (in_ds < phase_ds) {
        rest_ds = phase_ds - in_ds;
    } else {
        rest_ds = in_ds / 2u;   /* past the measured time: grows with the overrun */
        *uncertain = 1;
    }
    uint32_t left = rest_ds + next_ds;
    if (left > 0xFFFEu * 10u) left = 0xFFFEu * 10u;
    return (uint16_t)((left + 9u) / 10u);
}
