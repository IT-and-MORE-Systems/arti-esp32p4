set(desk_requires simplego_core simplego_tor vfs esp_driver_uart esp_driver_gpio esp_eth esp_netif esp_event
                  nvs_flash spi_flash esp_psram esp_app_format pthread esp_timer lwip vfs esp_hw_support esp_partition)
# #102: the core's tracked allocator, for its memory figures (cores from b329744 on).
if(EXISTS "${SIMPLEGO_DIR}/components/sg_mem")
    list(APPEND desk_requires sg_mem)
endif()
list(APPEND desk_requires fatfs sdmmc esp_driver_sdmmc esp_driver_gpio)  # #103: the SD card for the directory slots
idf_component_register(SRCS "app.c" "lab.c" "lab112.c" "lab113.c" "lab115.c" "lab167.c" "lab169.c" "lab172.c" "netcount.c" "resolver.c" "flash_owner.c" "posix_ids.c" "sdcard.c"
    PRIV_REQUIRES ${desk_requires}
    WHOLE_ARCHIVE)
if(NOT CONFIG_IDF_TARGET_ESP32P4 OR NOT CONFIG_LIBC_PICOLIBC OR NOT CONFIG_ESPTOOLPY_FLASHSIZE_32MB
   OR (NOT CONFIG_SPIRAM_XIP_FROM_PSRAM AND NOT DESK_XIP_OFF) OR NOT CONFIG_SPIRAM_USE_CAPS_ALLOC
   OR NOT CONFIG_ESP_CONSOLE_UART_DEFAULT OR NOT CONFIG_ESP_CONSOLE_UART_BAUDRATE EQUAL 115200
   OR NOT CONFIG_ETH_USE_ESP32_EMAC OR CONFIG_LWIP_IPV6
   OR NOT CONFIG_SIMPLEGO_TEST_SERIAL_BY_DEVICE OR CONFIG_SIMPLEGO_TEST_NET_COUNT OR CONFIG_SIMPLEGO_TEST_TIME_MANUAL)
    message(FATAL_ERROR "Unexpected Waveshare P4 memory, UART, Ethernet or core test configuration")
endif()
# Resolver refusals (#080), the flash owner for tor_state and tor_dir (#082/#086) and the
# lwIP counters of the whole board (#088, netcount.c; the core's own counter is off).
target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=getaddrinfo,--wrap=lwip_getaddrinfo,--wrap=gethostbyname,--wrap=lwip_gethostbyname,--wrap=gethostbyname_r,--wrap=lwip_gethostbyname_r,--wrap=getnameinfo,--wrap=esp_partition_write,--wrap=esp_partition_write_raw,--wrap=esp_partition_erase_range,--wrap=tcp_connect,--wrap=udp_send,--wrap=udp_sendto,--wrap=udp_sendto_if,--wrap=udp_sendto_if_src,--wrap=dns_gethostbyname,--wrap=dns_gethostbyname_addrtype")

# #112 (lab): -PhoneHeapKB of build-desk.ps1.
if(DESK_PHONE_HEAP_KB)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE DESK_PHONE_HEAP_KB=${DESK_PHONE_HEAP_KB})
endif()

# #113 (lab): -ArenaKB of build-desk.ps1 (the region of a Phone-like boot).
if(DESK_ARENA_KB)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE DESK_ARENA_KB=${DESK_ARENA_KB})
endif()
# #130 (LAB ONLY): the region in bytes (8,000,000 is not a whole KiB); wins over DESK_ARENA_KB.
if(DESK_ARENA_BYTES)
    target_compile_definitions(${COMPONENT_LIB} PRIVATE DESK_ARENA_BYTES=${DESK_ARENA_BYTES})
endif()
