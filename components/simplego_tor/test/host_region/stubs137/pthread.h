#pragma once
/* #137 host: ESP-IDF's pthread types (32-bit handles) and the four real
 * functions the wrap falls back to (counted by test_sync_137.c). */
#include <stdint.h>
typedef uint32_t sgh_pthread_mutex_t;
typedef uint32_t sgh_pthread_cond_t;
typedef struct { int is_initialized; int type; } sgh_pthread_mutexattr_t;
typedef struct { int is_initialized; } sgh_pthread_condattr_t;
#define pthread_mutex_t sgh_pthread_mutex_t
#define pthread_cond_t sgh_pthread_cond_t
#define pthread_mutexattr_t sgh_pthread_mutexattr_t
#define pthread_condattr_t sgh_pthread_condattr_t
#define PTHREAD_MUTEX_NORMAL 0
#define PTHREAD_MUTEX_RECURSIVE 1
#define PTHREAD_MUTEX_ERRORCHECK 2
#define PTHREAD_MUTEX_INITIALIZER ((pthread_mutex_t)0xFFFFFFFF)
#define PTHREAD_COND_INITIALIZER ((pthread_cond_t)0xFFFFFFFF)
#define pthread_mutexattr_gettype sgh_pthread_mutexattr_gettype
static inline int sgh_pthread_mutexattr_gettype(const pthread_mutexattr_t *a, int *t)
{
    if (!a->is_initialized) return 22;
    *t = a->type;
    return 0;
}
