#pragma once
#include <stdint.h>
typedef intptr_t _lock_t;
void _lock_acquire_recursive(_lock_t *l);
void _lock_release_recursive(_lock_t *l);
