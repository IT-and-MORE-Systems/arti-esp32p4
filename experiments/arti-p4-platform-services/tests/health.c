/* White-box observations live only in this isolated child executable. */
#include "../files/p4-image/main/entropy.c"
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>

static unsigned enabled, samples, fault_at = ~0u;
static uint8_t expected[130];
static bool stuck, startup_bad;
static unsigned scripted;

void platform_source_enable(void) { ++enabled; }
bool platform_source_read(uint8_t *out, size_t n)
{
    for (size_t i = 0; i < n; ++i) {
        if (samples == fault_at) return false;
        ++samples;
        out[i] = stuck || startup_bad ? 0 : (uint8_t)(samples % 199);
        if (scripted) {
            /* Separate each matching reference by exactly one other byte. */
            out[i] = (scripted++ % 2) ? 231 : 11;
        }
    }
    return true;
}
_Noreturn void platform_source_fatal(void)
{
    assert(state == FATAL);
    platform_entropy_fill(NULL, 0);
    assert(state == FATAL && !TryAcquireSRWLockExclusive(&lock));
    for (size_t i = 0; i < sizeof(expected); ++i) assert(!expected[i]);
    /* Re-entry to the locked public API is impossible after the fatal hook. */
    puts("FATAL_LATCHED_AND_CLEARED");
    exit(48);
}

int main(int argc, char **argv)
{
    assert(argc == 2);
    const char *mode = argv[1];
    platform_entropy_fill(NULL, 0);
    assert(!platform_entropy_ready() && !samples);
    if (!strcmp(mode, "cold")) {
        memset(expected, 0xaa, sizeof(expected));
        platform_entropy_fill(expected, sizeof(expected));
    }
    startup_bad = !strcmp(mode, "startup");
    platform_entropy_init();
    platform_entropy_init();
    assert(enabled == 1 && samples == 512 && platform_entropy_ready());
    uint8_t scratch[64];
    if (!strcmp(mode, "partial")) {
        fault_at = samples + 65;
        memset(expected, 0xaa, sizeof(expected));
        platform_entropy_fill(expected, sizeof(expected));
    } else if (!strcmp(mode, "repetition")) {
        stuck = true;
        platform_entropy_fill(scratch, 11);
        assert(platform_entropy_ready());
        platform_entropy_fill(expected, 1);
    } else if (!strcmp(mode, "proportion")) {
        scripted = 1;
        platform_entropy_fill(scratch, 37); /* 19 matches */
        platform_entropy_fill(scratch, 1);
        assert(platform_entropy_ready());
        platform_entropy_fill(expected, 1);
    } else if (!strcmp(mode, "window")) {
        /* Reference count resets at byte 513. */
        scripted = 1;
        platform_entropy_fill(scratch, 36);
        scripted = 0;
        for (int i = 0; i < 7; ++i) platform_entropy_fill(scratch, 64);
        platform_entropy_fill(scratch, 28);
        assert(position == 0);
        scripted = 1;
        platform_entropy_fill(scratch, 37);
    }
    assert(platform_entropy_ready());
    puts("NORMAL_SUCCESS");
    return 0;
}
