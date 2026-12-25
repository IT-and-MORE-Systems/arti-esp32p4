#pragma once
#include <stdbool.h>
#include "esp_err.h"
typedef struct { const char *thread_name; bool inherit_cfg; } esp_pthread_cfg_t;
esp_err_t esp_pthread_get_cfg(esp_pthread_cfg_t *p);
