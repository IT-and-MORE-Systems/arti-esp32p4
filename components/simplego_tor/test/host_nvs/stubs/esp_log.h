/* #179 NVS host test: from tests/host of IT-and-MORE-Systems/simplego-phone, main f2495d9c. */
#pragma once
#include <stdio.h>
#define SG_NO_LOG(t, ...) do { if (0) { (void)(t); printf(__VA_ARGS__); } } while (0)
#define ESP_LOGE SG_NO_LOG
#define ESP_LOGW SG_NO_LOG
#define ESP_LOGI SG_NO_LOG
#define ESP_LOGD SG_NO_LOG
#define ESP_LOGV SG_NO_LOG
