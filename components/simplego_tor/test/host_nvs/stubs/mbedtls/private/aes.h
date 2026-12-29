/* #179 NVS host test: from tests/host of IT-and-MORE-Systems/simplego-phone, main f2495d9c. */
#pragma once
/* only for the encrypted NVS to compile: this test does not use it */
#include <stddef.h>
#define MBEDTLS_AES_ENCRYPT 1
#define MBEDTLS_AES_DECRYPT 0
typedef struct { int unused; } mbedtls_aes_xts_context;
static inline void mbedtls_aes_xts_init(mbedtls_aes_xts_context *c) { (void)c; }
static inline void mbedtls_aes_xts_free(mbedtls_aes_xts_context *c) { (void)c; }
static inline int mbedtls_aes_xts_setkey_enc(mbedtls_aes_xts_context *c, const unsigned char *k, unsigned n) { (void)c; (void)k; (void)n; return -1; }
static inline int mbedtls_aes_xts_setkey_dec(mbedtls_aes_xts_context *c, const unsigned char *k, unsigned n) { (void)c; (void)k; (void)n; return -1; }
static inline int mbedtls_aes_crypt_xts(mbedtls_aes_xts_context *c, int m, size_t n, const unsigned char d[16], const unsigned char *in, unsigned char *out)
{
    (void)c; (void)m; (void)n; (void)d; (void)in; (void)out;
    return -1;
}
