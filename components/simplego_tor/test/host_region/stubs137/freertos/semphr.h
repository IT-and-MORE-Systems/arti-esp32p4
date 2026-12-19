#pragma once
/* #137 host: a FreeRTOS semaphore model for sg_tor_sync.c (one thread). */
#include <stdint.h>
typedef long BaseType_t;
#define pdTRUE 1
#define pdFALSE 0
typedef struct { int kind; int count; void *holder; int live; int magic; uint8_t pad[64]; } StaticSemaphore_t;
typedef StaticSemaphore_t *SemaphoreHandle_t;
SemaphoreHandle_t xSemaphoreCreateMutexStatic(StaticSemaphore_t *b);
SemaphoreHandle_t xSemaphoreCreateRecursiveMutexStatic(StaticSemaphore_t *b);
BaseType_t xSemaphoreTake(SemaphoreHandle_t s, uint32_t t);
BaseType_t xSemaphoreGive(SemaphoreHandle_t s);
BaseType_t xSemaphoreTakeRecursive(SemaphoreHandle_t s, uint32_t t);
BaseType_t xSemaphoreGiveRecursive(SemaphoreHandle_t s);
void *xSemaphoreGetMutexHolder(SemaphoreHandle_t s);
void vSemaphoreDelete(SemaphoreHandle_t s);
void *xTaskGetCurrentTaskHandle(void);
