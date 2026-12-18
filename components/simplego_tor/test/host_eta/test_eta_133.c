/**
 * test_eta_133.c - #133 host tests of the estimate (sg_tor_eta.c).
 * 1. A cold consensus phase measured at 13.4 s that really takes 120 s
 *    (#132's Phone: 114 to 173 s left while 48 s was shown): with progress
 *    the estimate follows the rate; it never stands still for 10 s at a time.
 * 2. Without progress figures past the measured time: it grows, uncertain.
 * 3. Microdescriptors: done/total drives it; at 100 % the phase's rest is 0.
 * 4. Inside the measured time without progress: the table as before.
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdio.h>
#include <stdint.h>
#include "sg_tor_eta.h"

static int failures;
#define CHECK(c, ...) do { if (!(c)) { failures++; printf("FAIL %d: ", __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

int main(void)
{
    uint8_t u, bp; uint16_t pm;
    /* 1: cold DIR_CONSENSUS (table 471 ds to READY, next 337), 742 KiB arriving evenly over 120 s */
    uint16_t prev = 0; int still = 0, last_change = 0;
    for (int s = 1; s <= 119; s++) {
        int32_t kib = 742 * s / 120;
        uint16_t e = sgtor_eta_calc(471, 337, (uint32_t)s * 1000u, kib, 742, SGTOR_ETA_RATE_FLOOR, &u, &bp, &pm);
        if (s >= 10) {
            /* true rest: 120 - s + 33.7 */
            double truth = 120.0 - s + 33.7;
            CHECK(e > truth * 0.8 - 2 && e < truth * 1.25 + 2, "t=%d eta %u truth %.1f", s, e, truth);
            CHECK(bp == 1, "t=%d not from progress", s);
        }
        if (e == prev) { if (s - last_change >= 10) still++; } else last_change = s;
        prev = e;
    }
    CHECK(still == 0, "stood still for 10 s %d times", still);
    /* 2: no progress figures, past the measured time: grows, uncertain */
    uint16_t a = sgtor_eta_calc(471, 337, 30000, -1, 0, 0, &u, &bp, &pm);
    uint16_t b = sgtor_eta_calc(471, 337, 60000, -1, 0, 0, &u, &bp, &pm);
    CHECK(u == 1 && b > a && a >= 34, "overrun: %u then %u, uncertain %u", a, b, u);
    /* 3: microdescriptors 4,000 of 8,000 after 20 s (cold table 296, next 88) */
    uint16_t m = sgtor_eta_calc(296, 88, 20000, 4000, 8000, 0, &u, &bp, &pm);
    CHECK(bp == 1 && pm == 500 && m >= 28 && m <= 30, "md half: %u pm %u", m, pm);
    /* #135: at 100 % while the phase still runs the rest is an eighth of the time spent (was 0: the plateau) */
    m = sgtor_eta_calc(296, 88, 40000, 8000, 8000, 0, &u, &bp, &pm);
    CHECK(m == 14 && pm == 1000 && u == 1, "md done: %u", m);
    /* 4: inside the measured time, no progress: the table's rest (as #105) */
    m = sgtor_eta_calc(296, 88, 10000, -1, 0, 0, &u, &bp, &pm);
    CHECK(m == 20 && u == 0 && bp == 0, "table: %u", m);
    /* early rate (under 20 %) is uncertain */
    m = sgtor_eta_calc(471, 337, 5000, 74, 742, SGTOR_ETA_RATE_FLOOR, &u, &bp, &pm);
    CHECK(bp == 1 && u == 1, "early rate not uncertain");
    printf("test_eta_133: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
