/* Lightweight MCU transport and event declarations for the unchanged core API. */
#pragma once
#include "seam_port.h"
#include "eh_host_feat_rpc.h"
#define EH_HOST_VSERIAL_MCU_READY 1
#define EH_HOST_TYPE_MCU 1
#define EH_HOST_AUTO_FEAT_INIT 1
#define EH_HOST_CONNECT_WAITER_TIMEOUT_MS 5000
#define EH_HOST_FEAT_INIT_WAIT_MS 5000
#define EH_HOST_RPC_TIMEOUT_MS 17
#define EH_HOST_TRANSPORT_RC_OK 0
#define EH_HOST_PORT_ERR_TIMEOUT -2
#define ESP_ERR_INVALID_STATE -3
#define EH_HOST_EVENT 1
#define EH_HOST_EVENT_TRANSPORT_DOWN 2
#define EH_HOST_EVENT_TRANSPORT_UP 3
typedef int esp_err_t;
typedef enum { EH_HOST_ROLE_MCU, EH_HOST_ROLE_LINUX_USER, EH_HOST_ROLE_LINUX_KMOD } eh_host_role_t;
typedef struct { eh_host_role_t role; const char *vserial_device_path; unsigned flags; } eh_host_init_cfg_t;
typedef struct { int _placeholder; } eh_host_mcu_vserial_cfg_t;
int eh_host_port_mutex_lock_wait_ms(eh_host_port_mutex_t *, uint32_t);
int eh_host_init(const eh_host_init_cfg_t *);
int eh_host_deinit(void);
int eh_host_mcu_vserial_init(const eh_host_mcu_vserial_cfg_t *);
int eh_host_mcu_vserial_deinit(void);
const eh_host_rpc_io_ops_t *eh_host_mcu_vserial_get_ops(void);
const eh_host_rpc_proto_ops_t *eh_host_feat_rpc_ext_v2_proto_ops(void);
eh_host_id_ranges_t eh_host_feat_rpc_ext_v2_id_ranges(void);
bool eh_host_transport_is_config_valid(void);
int eh_host_transport_set_default_config(void);
void eh_host_transport_config_set_in_use(bool);
void eh_host_feat_system_init(void);
void eh_host_feat_system_deinit(void);
void eh_host_auto_deinit_features(void);
int eh_host_auto_init_wait(uint32_t);
int eh_host_core_bringup(void);
int esp_event_loop_create_default(void);
int esp_event_post(int, int32_t, void *, size_t, uint32_t);
