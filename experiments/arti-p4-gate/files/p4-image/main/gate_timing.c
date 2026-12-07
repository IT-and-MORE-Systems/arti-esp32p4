#include <stdatomic.h>
#include "esp_timer.h"
#include "esp_pthread.h"
#include "esp_heap_caps.h"
#include "esp_memory_utils.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

// Only the single writer calls begin/end. Main arms after each completion.
static atomic_bool armed;
static atomic_uint enter_us, exit_us;
static unsigned core, priority, stack_free, internal_stack, heap_internal, heap_psram;
static _Thread_local esp_pthread_cfg_t saved;

int gate_worker_config(void) {
    if (esp_pthread_get_cfg(&saved) != ESP_OK) saved = esp_pthread_get_default_config();
    esp_pthread_cfg_t cfg = saved;
    cfg.pin_to_core = 0;
    cfg.prio = 3;
    cfg.stack_size = 16384;
    cfg.stack_alloc_caps = MALLOC_CAP_INTERNAL | MALLOC_CAP_8BIT;
    cfg.inherit_cfg = false;
    return esp_pthread_set_cfg(&cfg);
}
void gate_worker_restore(void) { ESP_ERROR_CHECK(esp_pthread_set_cfg(&saved)); }

unsigned gate_now(void) { return (unsigned)esp_timer_get_time(); }
void gate_arm(void) {
    atomic_store(&enter_us, 0);
    atomic_store(&exit_us, 0);
    atomic_store(&armed, true);
}
unsigned gate_enter(void) { return atomic_load(&enter_us); }
unsigned gate_exit(void) { return atomic_load(&exit_us); }
void gate_set_begin(void) {
    if (atomic_load(&armed)) atomic_store(&enter_us, gate_now());
}
void gate_set_end(void) {
    if (!atomic_exchange(&armed, false)) return;
    atomic_store(&exit_us, gate_now());
    core = xPortGetCoreID();
    priority = uxTaskPriorityGet(NULL);
    stack_free = uxTaskGetStackHighWaterMark(NULL);
    int local;
    internal_stack = esp_ptr_internal(&local);
    heap_internal = heap_caps_get_free_size(MALLOC_CAP_8BIT | MALLOC_CAP_INTERNAL);
    heap_psram = heap_caps_get_free_size(MALLOC_CAP_8BIT | MALLOC_CAP_SPIRAM);
}
void gate_worker_metrics(unsigned out[6]) {
    out[0] = core; out[1] = priority; out[2] = stack_free; out[3] = internal_stack;
    out[4] = heap_internal; out[5] = heap_psram;
}
