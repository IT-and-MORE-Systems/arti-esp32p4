/**
 * test_eta_135.c - #135 host test of the estimate (sg_tor_eta.c): #134's cold
 * starts A (no load), B and E (under load) replayed.
 *
 * The inputs (phase, time in the phase, progress) are recovered from
 * board-134.json by gen_rows_135.py; the recovery is checked here: #133's rule
 * (copied below as it was at r133a) gives #134's eta_s again from them.
 * Then #135's rule with #135's cold table (sg_tor_status.c's estimate) per row:
 *  - no run of more than 2 equal values while the real time left changes
 *    (#134: 34 s for 6, 20 and 19 rows);
 *  - the error per phase (shown value minus real seconds left: mean, mean of
 *    the absolute, as a share of the real time left), printed for the report;
 *  - B and E: the first estimate within 25 % of the real time left (#134: 47 s
 *    with 353 s left), and the consensus phase's mean error within 25 %.
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include "sg_tor_eta.h"
#include "test_eta_135_rows.h"

static int failures;
#define CHECK(c, ...) do { if (!(c)) { failures++; printf("FAIL %d: ", __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

/* #133's rule (sg_tor_eta.c at r133a) and #105's cold table, for the recovery check only. */
static const uint16_t old_cold[SG_TOR_PHASE_COUNT] = {
    [SG_TOR_PHASE_GUARDS_LOAD] = 486, [SG_TOR_PHASE_CLOCK] = 483, [SG_TOR_PHASE_GUARDS_CONNECT] = 471,
    [SG_TOR_PHASE_DIR_CONSENSUS] = 471, [SG_TOR_PHASE_DIR_CERTS] = 337, [SG_TOR_PHASE_DIR_MICRODESCS] = 296,
    [SG_TOR_PHASE_FIRST_CIRCUIT] = 88, [SG_TOR_PHASE_RELAY_CONNECT] = 78, [SG_TOR_PHASE_RECONNECTING] = 78,
};
static uint16_t old_calc(uint16_t table_ds, uint16_t next_ds, uint32_t in_ms, int32_t done, int32_t total)
{
    uint32_t in_ds = in_ms / 100u, phase_ds = (uint32_t)table_ds - next_ds, rest_ds;
    if (total > 0 && done >= 0) {
        uint32_t pm = (uint64_t)(done > total ? total : done) * 1000u / (uint32_t)total;
        if (pm >= 1000u) rest_ds = 0;
        else if (pm >= 50u && in_ms >= 3000u) rest_ds = (uint32_t)((uint64_t)in_ds * (1000u - pm) / pm);
        else rest_ds = in_ds < phase_ds ? phase_ds - in_ds : in_ds / 2u;
    } else if (in_ds < phase_ds) rest_ds = phase_ds - in_ds;
    else rest_ds = in_ds / 2u;
    return (uint16_t)((rest_ds + next_ds + 9u) / 10u);
}

static uint16_t next_of(const uint16_t *t, uint8_t phase)
{
    for (unsigned p = phase + 1u; p <= SG_TOR_PHASE_RELAY_CONNECT; p++)
        if (t[p] && t[p] < t[phase]) return t[p];
    return 0;
}

static const char *pname(uint8_t p)
{
    switch (p) {
    case SG_TOR_PHASE_CLOCK: return "clock";
    case SG_TOR_PHASE_DIR_CONSENSUS: return "dir_consensus";
    case SG_TOR_PHASE_DIR_CERTS: return "dir_certs";
    case SG_TOR_PHASE_DIR_MICRODESCS: return "dir_microdescs";
    case SG_TOR_PHASE_FIRST_CIRCUIT: return "first_circuit";
    case SG_TOR_PHASE_RELAY_CONNECT: return "relay_connect";
    default: return "?";
    }
}

static void replay(const char *name, const replay_row_t *r, unsigned n, int loaded)
{
    const uint16_t *t = sgtor_eta_table(false);
    unsigned recovered = 0, run = 1, run_max = 1, old_run = 1, old_run_max = 1;
    uint16_t prev = 0, old_prev = 0;
    double sum[SG_TOR_PHASE_COUNT] = {0}, abs_sum[SG_TOR_PHASE_COUNT] = {0}, rel[SG_TOR_PHASE_COUNT] = {0};
    unsigned cnt[SG_TOR_PHASE_COUNT] = {0};
    printf("%s: phase in_s left old new\n", name);
    for (unsigned i = 0; i < n; i++) {
        uint8_t u, bp; uint16_t pm;
        uint16_t o = old_calc(old_cold[r[i].phase], next_of(old_cold, r[i].phase), r[i].in_ms, r[i].done, r[i].total);
        if (abs((int)o - (int)r[i].old_eta) <= 1) recovered++;
        uint8_t flags = r[i].phase == SG_TOR_PHASE_DIR_CONSENSUS ? SGTOR_ETA_RATE_FLOOR : 0;
        uint16_t e = sgtor_eta_calc(t[r[i].phase], next_of(t, r[i].phase), r[i].in_ms, r[i].done, r[i].total, flags, &u, &bp, &pm);
        printf("  %-15s %5.1f %4u %4u %4u%s\n", pname(r[i].phase), r[i].in_ms / 1000.0, r[i].left, r[i].old_eta, e, u ? " u" : "");
        if (i && e == prev && r[i].left != r[i - 1].left) { if (++run > run_max) run_max = run; } else run = 1;
        if (i && r[i].old_eta == old_prev && r[i].left != r[i - 1].left) { if (++old_run > old_run_max) old_run_max = old_run; } else old_run = 1;
        prev = e; old_prev = r[i].old_eta;
        double d = (double)e - r[i].left;
        if (loaded && r[i].phase == SG_TOR_PHASE_DIR_CONSENSUS)
            CHECK(d >= -0.25 * r[i].left && d <= 0.25 * r[i].left, "%s: consensus row %u: %u with %u s left", name, i, e, r[i].left);
        sum[r[i].phase] += d; abs_sum[r[i].phase] += d < 0 ? -d : d; rel[r[i].phase] += d / (r[i].left ? r[i].left : 1);
        cnt[r[i].phase]++;
    }
    printf("%s: inputs recovered %u of %u rows (#133's rule gives #134's value within 1 s)\n", name, recovered, n);
    printf("%s: longest run of equal values while the time left changes: #133 %u rows, #135 %u rows\n", name, old_run_max, run_max);
    for (unsigned p = 0; p < SG_TOR_PHASE_COUNT; p++)
        if (cnt[p]) printf("%s: error %-15s rows %2u  mean %+7.1f s  mean |error| %6.1f s  mean %+6.0f %%\n", name, pname((uint8_t)p),
                           cnt[p], sum[p] / cnt[p], abs_sum[p] / cnt[p], 100.0 * rel[p] / cnt[p]);
    CHECK(recovered * 100 >= n * 85, "%s: inputs recovered for %u of %u rows only", name, recovered, n);
    CHECK(run_max <= 2, "%s: %u equal values in a row", name, run_max);
    if (loaded) {
        /* the consensus phase under load (#134: 34 s shown with 300 to 200 s left) within 25 % on the mean */
        double c = rel[SG_TOR_PHASE_DIR_CONSENSUS] / cnt[SG_TOR_PHASE_DIR_CONSENSUS];
        CHECK(c > -0.25 && c < 0.25, "%s: consensus phase mean error %.0f %%", name, 100.0 * c);
        uint8_t u, bp; uint16_t pm;
        uint16_t e = sgtor_eta_calc(t[r[0].phase], next_of(t, r[0].phase), r[0].in_ms, r[0].done, r[0].total,
                                    r[0].phase == SG_TOR_PHASE_DIR_CONSENSUS ? SGTOR_ETA_RATE_FLOOR : 0, &u, &bp, &pm);
        CHECK(e >= r[0].left * 0.75 && e <= r[0].left * 1.25, "%s: first estimate %u with %u s left", name, e, r[0].left);
    }
}

int main(void)
{
    replay("A", rows_A, sizeof rows_A / sizeof rows_A[0], 0);
    replay("B", rows_B, sizeof rows_B / sizeof rows_B[0], 1);
    replay("E", rows_E, sizeof rows_E / sizeof rows_E[0], 1);
    /* Without progress figures the estimate still moves: 30 s of a phase in 5 s rows. */
    const uint16_t *t = sgtor_eta_table(false);
    uint16_t prev = 0; unsigned run = 1, run_max = 1;
    for (uint32_t ms = 0; ms <= 300000; ms += 5000) {
        uint8_t u, bp; uint16_t pm;
        uint16_t e = sgtor_eta_calc(t[SG_TOR_PHASE_DIR_CERTS], t[SG_TOR_PHASE_DIR_MICRODESCS], ms, -1, 0, 0, &u, &bp, &pm);
        if (ms && e == prev) { if (++run > run_max) run_max = run; } else run = 1;
        prev = e;
    }
    CHECK(run_max <= 2, "no progress: %u equal values in a row", run_max);
    /* Progress used up while the phase runs: grows with the time spent, uncertain. */
    uint8_t u, bp; uint16_t pm;
    uint16_t a = sgtor_eta_calc(1895, 455, 60000, 1000, 1000, 0, &u, &bp, &pm);
    uint16_t b = sgtor_eta_calc(1895, 455, 70000, 1000, 1000, 0, &u, &bp, &pm);
    CHECK(b > a && u == 1, "used up: %u then %u", a, b);
    /* The consensus phase: a figure that runs ahead never shortens the time rest. */
    a = sgtor_eta_calc(3445, 1975, 60000, 742, 742, SGTOR_ETA_RATE_FLOOR, &u, &bp, &pm);
    CHECK(a == (1470 - 600 + 1975 + 9) / 10, "floor: %u", a);
    printf("test_eta_135: %s (%d failures)\n", failures ? "FAIL" : "PASS", failures);
    return failures ? 1 : 0;
}
