#pragma once
/* #167: a task list for sg_tor_arena.c's census (FreeRTOS semantics:
 * uxTaskGetSystemState() writes nothing and returns 0 if the array is short). */
typedef unsigned UBaseType_t;
typedef void *TaskHandle_t;
typedef struct { TaskHandle_t xHandle; const char *pcTaskName; UBaseType_t usStackHighWaterMark; StackType_t *pxStackBase; int eCurrentState; } TaskStatus_t;
UBaseType_t uxTaskGetNumberOfTasks(void);
UBaseType_t uxTaskGetSystemState(TaskStatus_t *out, UBaseType_t n, void *t);
__attribute__((weak)) const char *host_task_name = "main";
static inline const char *pcTaskGetName(void *h) { (void)h; return host_task_name; }
__attribute__((weak)) unsigned char *host_stack_start = 0;
static inline void *xTaskGetStackStart(void *h) { (void)h; return host_stack_start; }
/* #182 host: a delay moves the test's clock; host_on_delay lets a test change the world meanwhile. */
#include "esp_timer.h"
#define pdMS_TO_TICKS(ms) ((unsigned)(ms) / 10u)
__attribute__((weak)) void (*host_on_delay)(void);
static inline void vTaskDelay(unsigned ticks) { host_time_us += (int64_t)ticks * 10000; if (host_on_delay) host_on_delay(); }
