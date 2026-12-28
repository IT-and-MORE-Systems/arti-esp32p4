/**
 * test_need_154.c - #154 host tests of the region admission (sg_tor_need.c).
 * Build and run (any host C compiler):
 *   gcc -std=c11 -Wall -Wextra -I.. -I../.. test_need_154.c ../../sg_tor_need.c -o t && ./t
 * 1. Phone comm-054: a cold start with the region set (8,000,000 B, empty) and
 *    the device's PSRAM low (10,706 KB free against the old 10,752 KB need)
 *    passes; the old rule outside the region would have blocked it.
 * 2. The consensus download of a running start (Tor holds part of the region)
 *    passes; a refresh and a new identity of a running Tor pass.
 * 3. A real shortage of the region blocks: a region too small, a region still
 *    holding an earlier start's bytes, a region without a block for the
 *    start's largest request.
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <stdio.h>
#include <stdint.h>
#include "sg_tor_need.h"

enum { COLD = 0, WARM, REFRESH, IDENTITY };   /* sg_tor_need_kind_t */
static int failures, checks;
#define CHECK(c, ...) do { checks++; if (!(c)) { failures++; printf("FAIL %d: ", __LINE__); printf(__VA_ARGS__); printf("\n"); } } while (0)

/* the old Phone rule (p4_tor.c tor_need before #154): the device's free PSRAM
 * outside the region against 10.5 MiB (cold) / 8.3 MiB (warm) */
static int old_rule_met(size_t device_free, int cold) {
    size_t need = (size_t)(cold ? 105 : 83) * 1024u * 1024u / 10u;
    return device_free >= need;
}

static sgtor_need_result_t judge(unsigned k, int running, size_t len, size_t used, size_t largest) {
    /* TLSF control structure: a few KB of the region are never free */
    size_t overhead = 6000;
    sgtor_need_region_t r = { .len = len, .free = len - used - overhead, .largest = largest, .used = used + overhead };
    sgtor_need_result_t v;
    sgtor_need_judge(k, running != 0, &r, &v);
    return v;
}

int main(void)
{
    const size_t REGION = 8000000;
    /* 1 */
    size_t device_free = 10706u * 1024u;
    CHECK(!old_rule_met(device_free, 1), "the old rule should block comm-054's cold start");
    sgtor_need_result_t v = judge(COLD, 0, REGION, 0, REGION - 6100);
    CHECK(v.met && v.short_by == 0, "cold start in an empty region: met %d short %u", v.met, v.short_by);
    v = judge(WARM, 0, REGION, 0, REGION - 6100);
    CHECK(v.met, "warm start in an empty region");
    /* the device's PSRAM even lower (2 MB free outside): the region decides */
    CHECK(!old_rule_met(2u << 20, 0) && judge(WARM, 0, REGION, 0, REGION - 6100).met, "device PSRAM 2 MB: warm met");
    /* Tor's boot-time statics left after a stop (#131 left_blocks): small */
    v = judge(COLD, 0, REGION, 64 * 1024, 7000000);
    CHECK(v.met, "cold start with 64 KiB of statics left: short %u", v.short_by);

    /* 2: running; Tor's own bytes are part of the need */
    v = judge(COLD, 1, REGION, 3200000, 300000);
    CHECK(v.met && v.block_need == 0, "consensus download of a running start: met %d short %u", v.met, v.short_by);
    v = judge(REFRESH, 1, REGION, 6000000, 200000);
    CHECK(v.met, "refresh of a running Tor: short %u", v.short_by);
    v = judge(IDENTITY, 1, REGION, 5000000, 1000000);
    CHECK(v.met, "new identity of a running Tor");

    /* 3: real shortages */
    v = judge(COLD, 0, 6000000, 0, 5990000);
    CHECK(!v.met && v.short_by > 1000000, "a 6 MB region must block a cold start (short %u)", v.short_by);
    v = judge(COLD, 1, 6000000, 3000000, 500000);
    CHECK(!v.met, "a 6 MB region must block a consensus download too");
    v = judge(COLD, 0, REGION, 1500000, 6000000);
    CHECK(!v.met && v.short_by > 700000, "1.5 MB held from an earlier start must block (short %u)", v.short_by);
    v = judge(WARM, 0, REGION, 0, 512 * 1024);
    CHECK(!v.met && v.short_by == 0, "no 1 MiB block must block a start (bytes enough, block short)");
    v = judge(REFRESH, 1, 7000000, 4000000, 2000000);
    CHECK(!v.met, "a 7 MB region must block a refresh (short %u)", v.short_by);
    v = judge(99, 0, REGION, 0, REGION - 6100);
    CHECK(v.need == SGTOR_NEED_REGION_COLD, "an unknown kind judges as cold");

    printf("test_need_154: %d checks, %d failures\n", checks, failures);
    return failures != 0;
}
