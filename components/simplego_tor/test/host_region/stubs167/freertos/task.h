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
