#pragma once
/* #139 host harness: the FreeRTOS pieces ESP-IDF 6.1.1's pthread_local_storage.c
 * uses (one CPU, no preemption: critical sections are empty). */
#include <stddef.h>
#include <stdint.h>
#define CONFIG_FREERTOS_THREAD_LOCAL_STORAGE_POINTERS 1
#define CONFIG_FREERTOS_TLSP_DELETION_CALLBACKS 1
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
#define portENTER_CRITICAL(m) ((void)(m))
#define portEXIT_CRITICAL(m) ((void)(m))
typedef long BaseType_t;
