/* #179 NVS host test: from tests/host of IT-and-MORE-Systems/simplego-phone, main f2495d9c. */
#pragma once
/* ESP-IDF's own NVS on a PC (test_nvs_foreign.c): what its sources expect
 * from other components, reduced to what a plain NVS uses */
#include <string.h>
#if defined(_WIN32) && !defined(__cplusplus) && !defined(mkdir)
#include <direct.h>
#include <sys/stat.h>
#define mkdir(p, m) _mkdir(p)           /* the C library here has no mode */
#endif
#define IDF_DEPRECATED(x)
typedef void *esp_blockdev_handle_t;
#ifdef __cplusplus
extern "C" {
#endif
#if !defined(__GLIBC__) || !__GLIBC_PREREQ(2, 38)   /* glibc has it from 2.38 */
static inline size_t strlcpy(char *d, const char *s, size_t n)
{
    size_t l = strlen(s);
    if (n) { size_t k = l < n - 1 ? l : n - 1; memcpy(d, s, k); d[k] = '\0'; }
    return l;
}
#endif
#ifdef __cplusplus
}
#endif
