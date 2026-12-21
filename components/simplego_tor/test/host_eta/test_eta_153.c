/**
 * test_eta_153.c - #153 host tests of the starting estimate (sg_tor_eta.c).
 * 1. Desk profile: the tables of #105/#135/#137 as before.
 * 2. Phone profile (setting b): the first estimate of a cold start is about
 *    200 s (19z5: real 199 to 214 s, 343 to 346 s were shown), of a warm start
 *    about 58 s (real 54 to 62 s, 26 s were shown).
 * 3. A start that reached READY gives the next start of its kind the device's
 *    own times; a phase it did not enter takes the next entered phase's time.
 * 4. A blocked start is not taken; a warm start does not change the cold table.
 * 5. Never standing still: a cold start that runs as the last one, with the
 *    consensus body arriving evenly, is followed within 15 % and the shown
 *    value changes at least every 10 s.
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdio.h>
#include <stdint.h>
#include "sg_tor_eta.h"

static int failures;
#define CHECK(c, ...) do { if (!(c)) { failures++; printf("FAIL %d: ", __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

/* The estimate at the start of `phase` as sg_tor_status.c makes it: the phase's table value and the next lower one. */
static uint16_t first(const uint16_t *t, uint8_t phase, uint32_t in_ms, int32_t done, int32_t total, uint8_t flags, uint8_t *u)
{
    uint8_t bp; uint16_t pm;
    uint16_t ds = t[phase], next = 0;
    for (unsigned p = phase + 1u; p <= SG_TOR_PHASE_RELAY_CONNECT; p++)
        if (t[p] && t[p] < ds) { next = t[p]; break; }
    return sgtor_eta_calc(ds, next, in_ms, done, total, flags, u, &bp, &pm);
}

/* One start: phases entered at the given seconds, READY at the end. */
static int run_start(bool warm, const uint8_t *ph, const uint32_t *at_s, int n, uint32_t ready_s, bool block)
{
    uint32_t base = 1000000u;   /* ms since boot */
    sgtor_eta_learn_begin();
    for (int i = 0; i < n; i++) sgtor_eta_learn_phase(ph[i], base + at_s[i] * 1000u);
    if (block) sgtor_eta_learn_phase(SG_TOR_PHASE_BLOCKED, base + at_s[n - 1] * 1000u + 500u);
    return sgtor_eta_learn_ready(warm, base + ready_s * 1000u);
}

int main(void)
{
    uint8_t u;
    /* 1: desk */
    sgtor_eta_set_profile(SGTOR_ETA_PROFILE_DESK);
    CHECK(sgtor_eta_table(false)[SG_TOR_PHASE_DIR_CONSENSUS] == 3445 && sgtor_eta_table(true)[SG_TOR_PHASE_GUARDS_LOAD] == 307 &&
          sgtor_eta_table_cold(true)[SG_TOR_PHASE_DIR_CONSENSUS] == 934, "desk tables changed");

    /* 2: Phone setting (b) */
    sgtor_eta_set_profile(SGTOR_ETA_PROFILE_PHONE_B);
    uint16_t cold0 = first(sgtor_eta_table(false), SG_TOR_PHASE_GUARDS_LOAD, 0, -1, 0, 0, &u);
    uint16_t warm0 = first(sgtor_eta_table(true), SG_TOR_PHASE_GUARDS_LOAD, 0, -1, 0, 0, &u);
    uint16_t cons0 = first(sgtor_eta_table_cold(false), SG_TOR_PHASE_DIR_CONSENSUS, 0, -1, 0, 0, &u);
    uint16_t cons0q = first(sgtor_eta_table_cold(true), SG_TOR_PHASE_DIR_CONSENSUS, 0, -1, 0, 0, &u);
    printf("  phone_b: cold first %u s (consensus %u s, quiet table %u s), warm first %u s\n", cold0, cons0, cons0q, warm0);
    CHECK(cold0 >= 190 && cold0 <= 215, "phone cold first %u s (real 199 to 214)", cold0);
    CHECK(cons0 == cons0q, "phone: one cold table (%u, %u)", cons0, cons0q);
    CHECK(warm0 >= 52 && warm0 <= 64, "phone warm first %u s (real 54 to 62)", warm0);

    /* 3: a cold start of this device: READY at 212 s */
    static const uint8_t cph[] = { SG_TOR_PHASE_GUARDS_LOAD, SG_TOR_PHASE_CLOCK, SG_TOR_PHASE_DIR_CONSENSUS, SG_TOR_PHASE_DIR_CERTS,
                                   SG_TOR_PHASE_DIR_MICRODESCS, SG_TOR_PHASE_FIRST_CIRCUIT, SG_TOR_PHASE_RELAY_CONNECT };
    static const uint32_t cat[] = { 0, 1, 4, 100, 104, 190, 200 };
    CHECK(!sgtor_eta_learned(false), "learned before a start");
    int n = run_start(false, cph, cat, 7, 212, false);
    const uint16_t *lc = sgtor_eta_table(false);
    CHECK(n == 7 && sgtor_eta_learned(false), "cold start not taken (%d)", n);
    CHECK(lc[SG_TOR_PHASE_GUARDS_LOAD] == 2120 && lc[SG_TOR_PHASE_DIR_CONSENSUS] == 2080 && lc[SG_TOR_PHASE_RELAY_CONNECT] == 120,
          "learned cold %u %u %u", lc[SG_TOR_PHASE_GUARDS_LOAD], lc[SG_TOR_PHASE_DIR_CONSENSUS], lc[SG_TOR_PHASE_RELAY_CONNECT]);
    CHECK(lc[SG_TOR_PHASE_GUARDS_CONNECT] == 2080, "not entered: the next entered phase's time (%u)", lc[SG_TOR_PHASE_GUARDS_CONNECT]);
    CHECK(lc[SG_TOR_PHASE_RECONNECTING] == lc[SG_TOR_PHASE_RELAY_CONNECT] && lc[SG_TOR_PHASE_DIR_STORED] == 0, "reconnecting/stored");
    CHECK(sgtor_eta_table_cold(true) == lc && sgtor_eta_table_cold(false) == lc, "the rate does not pick another table once learned");
    uint16_t c1 = first(lc, SG_TOR_PHASE_GUARDS_LOAD, 0, -1, 0, 0, &u);
    CHECK(c1 == 212, "next cold start's first estimate %u s", c1);
    /* warm: unchanged by a cold start, then its own */
    CHECK(!sgtor_eta_learned(true) && sgtor_eta_table(true)[SG_TOR_PHASE_GUARDS_LOAD] == 580, "warm changed by a cold start");
    static const uint8_t wph[] = { SG_TOR_PHASE_GUARDS_LOAD, SG_TOR_PHASE_CLOCK, SG_TOR_PHASE_DIR_STORED, SG_TOR_PHASE_FIRST_CIRCUIT,
                                   SG_TOR_PHASE_RELAY_CONNECT };
    static const uint32_t wat[] = { 0, 2, 5, 40, 48 };
    CHECK(run_start(true, wph, wat, 5, 57, false) == 5, "warm start not taken");
    const uint16_t *lw = sgtor_eta_table(true);
    CHECK(lw[SG_TOR_PHASE_GUARDS_LOAD] == 570 && lw[SG_TOR_PHASE_DIR_CERTS] == 170 && lw[SG_TOR_PHASE_DIR_CONSENSUS] == 0,
          "learned warm %u certs %u consensus %u", lw[SG_TOR_PHASE_GUARDS_LOAD], lw[SG_TOR_PHASE_DIR_CERTS], lw[SG_TOR_PHASE_DIR_CONSENSUS]);
    CHECK(sgtor_eta_table(false) == lc && lc[SG_TOR_PHASE_GUARDS_LOAD] == 2120, "cold changed by a warm start");

    /* 4: a blocked start (Arti retried) is not taken */
    static const uint32_t cat2[] = { 0, 1, 4, 400, 404, 490, 500 };
    CHECK(run_start(false, cph, cat2, 7, 512, true) == 0 && lc[SG_TOR_PHASE_GUARDS_LOAD] == 2120, "blocked start taken");
    /* a READY without a begun start (a reconnect) changes nothing */
    CHECK(sgtor_eta_learn_ready(false, 5000000u) == 0, "READY outside a start taken");

    /* 5: a cold start as the last one: the consensus phase (104 s from 2080 ds) with the body arriving evenly over its first 36 s (3/8 of the phase, the rule of #137) */
    uint16_t prev = 0; int still = 0, last_change = 0, off = 0;
    for (int s = 1; s <= 95; s++) {
        int32_t kib = s < 36 ? 742 * s / 36 : 742;
        uint16_t e = first(lc, SG_TOR_PHASE_DIR_CONSENSUS, (uint32_t)s * 1000u, kib, 742, SGTOR_ETA_BODY, &u);
        double truth = 208.0 - s;
        if (s >= 10 && (e < truth * 0.85 - 2 || e > truth * 1.15 + 2)) off++;
        if (e == prev) { if (s - last_change >= 10) still++; } else last_change = s;
        prev = e;
    }
    CHECK(still == 0 && off == 0, "consensus phase: stood still %d, off by more than 15 %% %d times", still, off);

    sgtor_eta_learn_forget();
    CHECK(!sgtor_eta_learned(false) && sgtor_eta_table(false)[SG_TOR_PHASE_GUARDS_LOAD] == 2000, "forget");
    printf("test_eta_153: %d failure(s)\n", failures);
    return failures ? 1 : 0;
}
