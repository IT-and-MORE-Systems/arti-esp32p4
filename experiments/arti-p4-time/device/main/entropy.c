#include "entropy.h"
#include <string.h>
#ifdef _WIN32
#include <windows.h>
static SRWLOCK lock = SRWLOCK_INIT;
#define LOCK() AcquireSRWLockExclusive(&lock)
#define UNLOCK() ReleaseSRWLockExclusive(&lock)
#else
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
static portMUX_TYPE install_lock = portMUX_INITIALIZER_UNLOCKED;
static StaticSemaphore_t storage;
static SemaphoreHandle_t lock;

static void acquire(void)
{
    /* Only handle publication uses the spinlock. ADC reads may block other
       callers on the statically allocated priority-inheriting task mutex. */
    portENTER_CRITICAL(&install_lock);
    if (!lock) lock = xSemaphoreCreateMutexStatic(&storage);
    portEXIT_CRITICAL(&install_lock);
    BaseType_t taken = xSemaphoreTake(lock, portMAX_DELAY);
    configASSERT(taken == pdTRUE);
}
#define LOCK() acquire()
#define UNLOCK() xSemaphoreGive(lock)
#endif

enum { WINDOW = 512, REPETITION_LIMIT = 12, PROPORTION_LIMIT = 20, BLOCK = 64 };
static enum { COLD, READY, FATAL } state;
static unsigned position, matches, repetitions, calls;
static uint8_t reference, previous;

static bool accept_sample(uint8_t sample)
{
    repetitions = repetitions && previous == sample ? repetitions + 1 : 1;
    previous = sample;
    if (position == 0) {
        reference = sample;
        matches = 0;
    }
    matches += sample == reference;
    position = (position + 1) % WINDOW;
    return repetitions < REPETITION_LIMIT && matches < PROPORTION_LIMIT;
}

/* Volatile writes also cover bytes copied before a later block failed. */
static void clear(void *buffer, size_t length)
{
    volatile uint8_t *p = buffer;
    while (length--) *p++ = 0;
}

static bool checked_blocks(uint8_t *out, size_t length)
{
    uint8_t block[BLOCK];
    bool ok = true;
    while (length && ok) {
        size_t n = length < BLOCK ? length : BLOCK;
        ok = platform_source_read(block, n);
        for (size_t i = 0; ok && i < n; ++i) ok = accept_sample(block[i]);
        if (ok && out) {
            memcpy(out, block, n);
            out += n;
        }
        length -= n;
    }
    clear(block, sizeof(block));
    return ok;
}

static _Noreturn void fail(void *out, size_t length)
{
    state = FATAL;
    if (out) clear(out, length);
    /* Keep the lock through target-wide stop. No competing seed can escape. */
    platform_source_fatal();
}

void platform_entropy_init(void)
{
    LOCK();
    if (state == FATAL) fail(NULL, 0);
    if (state == COLD) {
        platform_source_enable();
        if (!checked_blocks(NULL, WINDOW)) fail(NULL, 0);
        state = READY;
    }
    UNLOCK();
}

void platform_entropy_fill(void *out, size_t length)
{
    if (!length) return;
    LOCK();
    if (state != READY || !out || !checked_blocks(out, length)) fail(out, length);
    ++calls;
    UNLOCK();
}

bool platform_entropy_ready(void)
{
    LOCK();
    bool ready = state == READY;
    UNLOCK();
    return ready;
}

unsigned platform_entropy_calls(void)
{
    LOCK();
    unsigned value = calls;
    UNLOCK();
    return value;
}
