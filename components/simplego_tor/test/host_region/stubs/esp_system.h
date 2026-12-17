#pragma once
#include <stdlib.h>
static inline void esp_system_abort(const char *m) { (void)m; abort(); }
