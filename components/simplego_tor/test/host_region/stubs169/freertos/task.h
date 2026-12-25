#pragma once
typedef struct h_task *TaskHandle_t;
typedef enum { eRunning, eReady, eBlocked, eSuspended, eDeleted, eInvalid } eTaskState;
TaskHandle_t xTaskGetCurrentTaskHandle(void);
eTaskState eTaskGetState(TaskHandle_t t);
const char *pcTaskGetName(TaskHandle_t t);
void vTaskDelay(TickType_t n);
