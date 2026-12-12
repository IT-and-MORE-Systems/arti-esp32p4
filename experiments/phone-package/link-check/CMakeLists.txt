# #105: the Phone package, built as the Phone would link it (BUILD ONLY, not
# run: the desk board is an ESP32-P4 v1.3, the Phone's needs v3): the pinned
# Tor archive (or -D SIMPLEGO_TOR_ARCHIVE=...), the component's own platform
# layer, Wi-Fi through the ESP32-C6 (esp_hosted 3.1), the Phone's chip, PSRAM,
# TCP and partition settings (components/simplego_tor/profiles/phone.defaults).
#   idf.py -D SIMPLEGO_DIR=<SimpleGo clone> -D ESP_HOSTED_DIR=<esp_hosted 3.1.0> build
cmake_minimum_required(VERSION 3.22)
foreach(v SIMPLEGO_DIR ESP_HOSTED_DIR)
    if(NOT DEFINED ${v})
        message(FATAL_ERROR "Set ${v}")
    endif()
endforeach()
get_filename_component(TOR_DIR "${CMAKE_CURRENT_LIST_DIR}/../../../components/simplego_tor" ABSOLUTE)
set(EXTRA_COMPONENT_DIRS
    "${SIMPLEGO_DIR}/components/simplego_core"
    "${SIMPLEGO_DIR}/components/wolfssl"
    "${SIMPLEGO_DIR}/components/sntrup761"
    "${SIMPLEGO_DIR}/components/zstd"
    "${ESP_HOSTED_DIR}"
    "${TOR_DIR}")
if(EXISTS "${SIMPLEGO_DIR}/components/sg_mem")
    list(APPEND EXTRA_COMPONENT_DIRS "${SIMPLEGO_DIR}/components/sg_mem")
endif()
set(SDKCONFIG_DEFAULTS "${TOR_DIR}/profiles/phone.defaults;${CMAKE_CURRENT_LIST_DIR}/sdkconfig.defaults")
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(sg_phone_link_check)
