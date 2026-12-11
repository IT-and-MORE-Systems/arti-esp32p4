# SimpleGo Tor transport (sg_transport.h, API version 1) on Arti, for the
# ESP32-P4 laboratory (#086). The Rust side (rust/) is built into the Tor
# archive by the lab build (experiments/arti-p4-smp); pass its path as
# SIMPLEGO_TOR_ARCHIVE. Without it, only the C glue is built (and the image
# does not link).
# SPDX-License-Identifier: AGPL-3.0
idf_component_register(
    SRCS "sg_transport_tor.c" "sg_tor_status.c" "sg_tor_hw.c"
    INCLUDE_DIRS "include"
    REQUIRES simplego_core
    PRIV_REQUIRES pthread esp_hw_support esp_timer mbedtls)
if(DEFINED SIMPLEGO_TOR_ARCHIVE AND NOT CMAKE_BUILD_EARLY_EXPANSION)
    if(NOT IS_ABSOLUTE "${SIMPLEGO_TOR_ARCHIVE}" OR NOT EXISTS "${SIMPLEGO_TOR_ARCHIVE}")
        message(FATAL_ERROR "SIMPLEGO_TOR_ARCHIVE must name the cross-built Tor archive")
    endif()
    add_prebuilt_library(simplego_tor_rust "${SIMPLEGO_TOR_ARCHIVE}"
        PRIV_REQUIRES esp_libc vfs pthread lwip esp_timer esp_hw_support cxx bootloader_support)
    target_link_libraries(${COMPONENT_LIB} PUBLIC simplego_tor_rust)
    # #097: sg_tor_hw.c is called only from the Rust archive, which the linker
    # reads after this component: keep its two functions.
    target_link_libraries(${COMPONENT_LIB} INTERFACE "-u sgtor_hw_sha" "-u sgtor_hw_rsa_verify_raw")
endif()
