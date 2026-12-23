#pragma once
/* #169 host: the part of ESP-IDF's pthread API sg_tor_reap.c uses. */
#include <stdint.h>
#include <stdlib.h>
#include <sys/types.h>
typedef uintptr_t sgh_pthread_t;
typedef struct { int detachstate; } sgh_pthread_attr_t;
#define pthread_t sgh_pthread_t
#define pthread_attr_t sgh_pthread_attr_t
#define PTHREAD_CREATE_DETACHED 1
