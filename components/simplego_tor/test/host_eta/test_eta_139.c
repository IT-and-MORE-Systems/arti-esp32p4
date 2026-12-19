/**
 * test_eta_139.c - #139 host test of the estimate (sg_tor_eta.c): the cold
 * starts of #134 (A without load, B and E under load), #136 (A, B) and #138
 * (A, B) replayed with the consensus response body's own bytes
 * (gen_rows_139.py from the desk captures) and the cold table picked by the
 * body's measured rate. #138 B: two consensus bodies refused, BLOCKED for
 * 147 s while Arti retried; its rows go through sgtor_eta_retry_phase (the
 * phase it blocked in, begun again at the block), as sg_tor_status.c does.
 *
 * Per row, as sg_tor_status.c's eta_progress: the table is #135's (under load)
 * until the consensus body's rate is known (sgtor_eta_quiet), then the quiet
 * or the loaded one for the rest of the start; the consensus phase with
 * SGTOR_ETA_BODY. Printed per start and phase: the error (shown minus real
 * seconds left: mean, mean of the absolute, as a share of the time left), next
 * to the board's own figure (r133a for #134, r135a for #136).
 * Asserted: the rate picks quiet for both A and loaded for B, B, E; no run of
 * more than 2 equal values while the real time left changes; under load the
 * consensus phase within 25 % on the mean; without load, every row from the
 * consensus phase's second row on within 40 % plus 10 s (the board showed 2.8
 * to 3.7 times the time left there).
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "sg_tor_eta.h"
#include "test_eta_139_rows.h"

static int failures;
#define CHECK(c, ...) do { if (!(c)) { failures++; printf("FAIL %d: ", __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

static uint16_t next_of(const uint16_t *t, uint8_t phase)
{
    for (unsigned p = phase + 1u; p <= SG_TOR_PHASE_RELAY_CONNECT; p++)
        if (t[p] && t[p] < t[phase]) return t[p];
    return 0;
}

static const char *pname(uint8_t p)
{
    switch (p) {
    case SG_TOR_PHASE_GUARDS_LOAD: return "guards_load";
    case SG_TOR_PHASE_CLOCK: return "clock";
    case SG_TOR_PHASE_DIR_CONSENSUS: return "dir_consensus";
    case SG_TOR_PHASE_DIR_CERTS: return "dir_certs";
    case SG_TOR_PHASE_DIR_MICRODESCS: return "dir_microdescs";
    case SG_TOR_PHASE_FIRST_CIRCUIT: return "first_circuit";
    case SG_TOR_PHASE_RELAY_CONNECT: return "relay_connect";
    case SG_TOR_PHASE_BLOCKED: return "blocked";
    default: return "?";
    }
}

static void replay(const char *name, const replay139_t *r, unsigned n, int loaded)
{
    int quiet = -1;
    unsigned run = 1, run_max = 1, cons_seen = 0;
    uint16_t prev = 0;
    double sum[SG_TOR_PHASE_COUNT] = {0}, abs_sum[SG_TOR_PHASE_COUNT] = {0}, rel[SG_TOR_PHASE_COUNT] = {0};
    double bsum[SG_TOR_PHASE_COUNT] = {0}, brel[SG_TOR_PHASE_COUNT] = {0};
    unsigned cnt[SG_TOR_PHASE_COUNT] = {0};
    printf("%s: phase in_s done left board new\n", name);
    for (unsigned i = 0; i < n; i++) {
        uint8_t ph = r[i].phase, u, bp; uint16_t pm;
        uint8_t ep = ph == SG_TOR_PHASE_BLOCKED ? sgtor_eta_retry_phase(r[i].before) : ph;
        if (ep >= SG_TOR_PHASE_COUNT) { printf("  %s row %u: no retry phase\n", name, i); failures++; continue; }
        if (ep == SG_TOR_PHASE_DIR_CONSENSUS && quiet < 0) quiet = sgtor_eta_quiet(r[i].done, r[i].in_ms);
        const uint16_t *t = sgtor_eta_table_cold(quiet == 1);
        uint8_t flags = ep == SG_TOR_PHASE_DIR_CONSENSUS ? SGTOR_ETA_BODY : 0;
        uint16_t e = sgtor_eta_calc(t[ep], next_of(t, ep), r[i].in_ms, r[i].done, r[i].total, flags, &u, &bp, &pm);
        if (ph == SG_TOR_PHASE_BLOCKED) u = 1;
        printf("  %-15s %5.1f %5d %4u %4u %4u%s%s\n", pname(ph), r[i].in_ms / 1000.0, r[i].done, r[i].left, r[i].board_eta, e,
               u ? " u" : "", quiet == 1 ? " quiet" : quiet == 0 ? " load" : "");
        if (i && e == prev && r[i].left != r[i - 1].left) { if (++run > run_max) run_max = run; } else run = 1;
        prev = e;
        double d = (double)e - r[i].left, bd = (double)r[i].board_eta - r[i].left, L = r[i].left ? r[i].left : 1;
        if (ph == SG_TOR_PHASE_DIR_CONSENSUS && cons_seen++ >= 1 && !loaded)
            CHECK(d <= 0.4 * L + 10 && d >= -0.4 * L - 10, "%s: quiet row %u: %u with %u s left", name, i, e, r[i].left);
        sum[ph] += d; abs_sum[ph] += d < 0 ? -d : d; rel[ph] += d / L;
        bsum[ph] += bd; brel[ph] += bd / L;
        cnt[ph]++;
    }
    printf("%s: table %s, longest run of equal values while the time left changes: %u rows\n", name,
           quiet == 1 ? "quiet" : quiet == 0 ? "loaded" : "none", run_max);
    for (unsigned p = 0; p < SG_TOR_PHASE_COUNT; p++)
        if (cnt[p]) printf("%s: error %-15s rows %2u  board mean %+7.1f s (%+5.0f %%)  #139 mean %+7.1f s  |error| %6.1f s  %+5.0f %%\n",
                           name, pname((uint8_t)p), cnt[p], bsum[p] / cnt[p], 100.0 * brel[p] / cnt[p], sum[p] / cnt[p],
                           abs_sum[p] / cnt[p], 100.0 * rel[p] / cnt[p]);
    CHECK(quiet == (loaded ? 0 : 1), "%s: table %d, expected %s", name, quiet, loaded ? "loaded" : "quiet");
    CHECK(run_max <= 2, "%s: %u equal values in a row", name, run_max);
    if (loaded && cnt[SG_TOR_PHASE_DIR_CONSENSUS]) {
        double c = rel[SG_TOR_PHASE_DIR_CONSENSUS] / cnt[SG_TOR_PHASE_DIR_CONSENSUS];
        /* #138 B's consensus phase held two refused bodies (no table can know a refusal ahead) */
        if (strcmp(name, "B138") != 0)
            CHECK(c > -0.25 && c < 0.25, "%s: consensus phase mean error %.0f %%", name, 100.0 * c);
    }
}

int main(void)
{
    for (unsigned s = 0; s < sizeof starts139 / sizeof starts139[0]; s++)
        replay(starts139[s].name, starts139[s].rows, starts139[s].n, starts139[s].loaded);
    /* The rate rule: 5 % and 3 s, 25 KiB/s. */
    CHECK(sgtor_eta_quiet(36, 10000) == -1 && sgtor_eta_quiet(400, 2999) == -1, "not known early");
    CHECK(sgtor_eta_quiet(250, 5000) == 1 && sgtor_eta_quiet(100, 5000) == 0, "quiet 50 KiB/s, loaded 20 KiB/s");
    /* The body complete: the time rest, which still moves. */
    uint8_t u, bp; uint16_t pm;
    const uint16_t *t = sgtor_eta_table_cold(false);
    uint16_t a = sgtor_eta_calc(t[SG_TOR_PHASE_DIR_CONSENSUS], t[SG_TOR_PHASE_DIR_CERTS], 60000, 742, 742, SGTOR_ETA_BODY, &u, &bp, &pm);
    uint16_t b = sgtor_eta_calc(t[SG_TOR_PHASE_DIR_CONSENSUS], t[SG_TOR_PHASE_DIR_CERTS], 65000, 742, 742, SGTOR_ETA_BODY, &u, &bp, &pm);
    CHECK(a == b + 5, "body complete: %u then %u", a, b);
    printf("test_eta_139: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
