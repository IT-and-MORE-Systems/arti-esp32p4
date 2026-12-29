# #092 headless desk messenger on the Waveshare ESP32-P4 (COM8, LAB ONLY):
# the SimpleGo core (read only, pinned clone) with the Arti Tor transport,
# Ethernet as the only uplink (Wi-Fi off) and the clock established over Tor.
cmake_minimum_required(VERSION 3.22)
if(NOT DEFINED SIMPLEGO_DIR)
    message(FATAL_ERROR "Set SIMPLEGO_DIR to the SimpleGo clone (5232f3f or b329744)")
endif()
if(NOT DEFINED SIMPLEGO_TOR_DIR)
    message(FATAL_ERROR "Set SIMPLEGO_TOR_DIR to components/simplego_tor of arti-esp32p4")
endif()
set(EXTRA_COMPONENT_DIRS
    "${SIMPLEGO_DIR}/components/simplego_core"
    "${SIMPLEGO_DIR}/components/wolfssl"
    "${SIMPLEGO_DIR}/components/sntrup761"
    "${SIMPLEGO_DIR}/components/zstd"
    "${SIMPLEGO_TOR_DIR}")
# Core b329744 (fix/phone-18t-core) needs its tracked allocator component (#092 addendum 2).
if(EXISTS "${SIMPLEGO_DIR}/components/sg_mem")
    list(APPEND EXTRA_COMPONENT_DIRS "${SIMPLEGO_DIR}/components/sg_mem")
endif()
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
# #179: ESP-IDF's NVS loses a record when the power goes while it is replaced; tor_state holds the Guard state.
include("${SIMPLEGO_TOR_DIR}/../../tools/cmake/nvs_page_fix.cmake")
project(sg_desk_device)
sg_nvs_page_fix()
