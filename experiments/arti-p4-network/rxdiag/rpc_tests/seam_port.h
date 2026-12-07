#pragma once
#include <stdint.h>
#include <stdlib.h>
#include <stdbool.h>
#define EH_HOST_PORT_OK 0
#define ESP_OK 0
#define EH_HOST_PORT_WAIT_FOREVER UINT32_MAX
#define ESP_TRANSPORT_SDIO_MAX_BUF_SIZE 1536
#define EH_ESP_PAYLOAD_HEADER_V2_OFFSET 32
static inline void rpc_test_log(const char *tag,const char *fmt,...) { (void)tag; (void)fmt; }
#define ESP_LOGD(...) do { if (0) rpc_test_log(__VA_ARGS__); } while (0)
#define ESP_LOGW(...) ((void)0)
#define ESP_LOGE(...) ((void)0)
typedef int eh_host_port_err_t;
typedef struct mutex eh_host_port_mutex_t;
typedef struct semaphore eh_host_port_sem_t;
typedef struct queue eh_host_port_queue_t;
typedef struct task eh_host_port_task_t;
typedef struct {
    void (*fn)(void *);
    void *arg;
    unsigned stack_bytes, priority;
    const char *name;
} eh_host_port_task_create_cfg_t;

eh_host_port_mutex_t *eh_host_port_mutex_create(void);
int eh_host_port_mutex_lock(eh_host_port_mutex_t *);
int eh_host_port_mutex_unlock(eh_host_port_mutex_t *);
void eh_host_port_mutex_destroy(eh_host_port_mutex_t *);
eh_host_port_sem_t *eh_host_port_sem_create(void);
int eh_host_port_sem_wait_ms(eh_host_port_sem_t *, uint32_t);
int eh_host_port_sem_post(eh_host_port_sem_t *);
void eh_host_port_sem_destroy(eh_host_port_sem_t *);
eh_host_port_queue_t *eh_host_port_queue_create(size_t, size_t);
int eh_host_port_queue_send(eh_host_port_queue_t *, const void *, uint32_t);
int eh_host_port_queue_receive(eh_host_port_queue_t *, void *, uint32_t);
void eh_host_port_queue_destroy(eh_host_port_queue_t *);
int eh_host_port_task_create(const eh_host_port_task_create_cfg_t *, eh_host_port_task_t **);
void eh_host_port_task_join(eh_host_port_task_t *);
void eh_host_port_task_destroy(eh_host_port_task_t *);
void eh_host_port_task_delay_ms(uint32_t);
typedef void *esp_timer_handle_t;
typedef struct { void (*callback)(void *); void *arg; const char *name; } esp_timer_create_args_t;
int esp_timer_create(const esp_timer_create_args_t *, esp_timer_handle_t *);
int esp_timer_start_once(esp_timer_handle_t, uint64_t);
int esp_timer_stop(esp_timer_handle_t);
int esp_timer_delete(esp_timer_handle_t);
int64_t esp_timer_get_time(void);
void rpc_test_free(void *);
#define free(ptr) rpc_test_free(ptr)
