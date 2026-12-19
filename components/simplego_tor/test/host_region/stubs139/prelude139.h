#pragma once
/* #139 host harness: forced in front of ESP-IDF's pthread_local_storage.c and
 * sg_tor_tls.c (gcc -include); the target's toolchain headers bring these. */
#include <assert.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdlib.h>
void *h139_malloc(size_t n);
void *h139_calloc(size_t a, size_t b);
void h139_free(void *p);
