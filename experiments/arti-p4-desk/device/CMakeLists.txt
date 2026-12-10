# #092 headless desk messenger on the Waveshare ESP32-P4 (COM8, LAB ONLY):
# the SimpleGo core (read only, pinned clone) with the Arti Tor transport,
# Ethernet as the only uplink (Wi-Fi off) and the clock established over Tor.
cmake_minimum_required(VERSION 3.22)
if(NOT DEFINED SIMPLEGO_DIR)
    message(FATAL_ERROR "Set SIMPLEGO_DIR to the SimpleGo clone (5232f3f)")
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
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(sg_desk_device)
