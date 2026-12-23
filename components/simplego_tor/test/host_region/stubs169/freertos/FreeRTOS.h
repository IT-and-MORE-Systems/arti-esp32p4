#pragma once
typedef int portMUX_TYPE;
#define portMUX_INITIALIZER_UNLOCKED 0
void h_enter(void); void h_exit(void);
#define portENTER_CRITICAL(l) ((void)(l), h_enter())
#define portEXIT_CRITICAL(l) ((void)(l), h_exit())
typedef unsigned TickType_t;
#define pdMS_TO_TICKS(x) (x)
