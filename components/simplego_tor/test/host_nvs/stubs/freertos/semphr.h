/* #179 NVS host test: from tests/host of IT-and-MORE-Systems/simplego-phone, main f2495d9c. */
#pragma once
#include "FreeRTOS.h"
typedef void *SemaphoreHandle_t;
typedef struct { int x; } StaticSemaphore_t;
#define xSemaphoreCreateBinary() ((SemaphoreHandle_t)1)
#define vSemaphoreDelete(s) ((void)(s))
#define xSemaphoreCreateMutexStatic(b) ((SemaphoreHandle_t)(b))
#define xSemaphoreTake(m, t) ((void)(m), pdTRUE)
#define xSemaphoreGive(m) ((void)(m))
