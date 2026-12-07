#include "sg_entropy.h"
#include "sg_time.h"
#include <string.h>

/* The phone supplies these instead of the standalone source and provider. */
bool platform_entropy_ready(void) { return sg_entropy_ok(); }
void platform_entropy_fill(void *out, size_t length)
{
    if (!length) return;
    if (!sg_entropy_ok() || sg_entropy_fill(out, length) != SG_ENTROPY_OK || !sg_entropy_ok()) {
        volatile unsigned char *p = out;
        while (length--) *p++ = 0;
        sg_entropy_fatal("tor entropy");
    }
}
