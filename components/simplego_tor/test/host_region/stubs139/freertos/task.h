#pragma once
/* #139 host harness: tasks are slots of a table; the test picks the running one
 * (host139_cur). TLS pointer index 0 and its deletion callback as in FreeRTOS
 * (tasks.c: the callback runs when the TCB is deleted). */
#include "freertos/FreeRTOS.h"
typedef struct host139_task *TaskHandle_t;
typedef void (*TlsDeleteCallbackFunction_t)(int, void *);
struct host139_task { void *tls; TlsDeleteCallbackFunction_t cb; };
extern struct host139_task host139_tasks[];
extern int host139_cur;
static inline TaskHandle_t xTaskGetCurrentTaskHandle(void) { return &host139_tasks[host139_cur]; }
static inline TaskHandle_t host139_h(TaskHandle_t h) { return h ? h : xTaskGetCurrentTaskHandle(); }
static inline void *pvTaskGetThreadLocalStoragePointer(TaskHandle_t h, BaseType_t i) { (void)i; return host139_h(h)->tls; }
static inline void vTaskSetThreadLocalStoragePointer(TaskHandle_t h, BaseType_t i, void *v) { (void)i; host139_h(h)->tls = v; }
static inline void vTaskSetThreadLocalStoragePointerAndDelCallback(TaskHandle_t h, BaseType_t i, void *v, TlsDeleteCallbackFunction_t cb)
{ (void)i; host139_h(h)->tls = v; host139_h(h)->cb = cb; }
