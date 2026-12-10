idf_component_register(SRCS "app.c" "netcount.c" "resolver.c" "entropy.c" "source.c" "flash_owner.c" "posix_ids.c"
    PRIV_REQUIRES esp_driver_uart esp_driver_gpio esp_eth esp_netif esp_event nvs_flash spi_flash esp_psram
                  bootloader_support esp_app_format pthread esp_timer lwip vfs esp_hw_support cxx esp_partition
    WHOLE_ARCHIVE)
if(NOT CONFIG_IDF_TARGET_ESP32P4 OR NOT CONFIG_LIBC_PICOLIBC OR NOT CONFIG_ESPTOOLPY_FLASHSIZE_32MB
   OR NOT CONFIG_SPIRAM_XIP_FROM_PSRAM OR NOT CONFIG_SPIRAM_USE_CAPS_ALLOC OR NOT CONFIG_SPIRAM_SPEED_200M
   OR NOT CONFIG_ESP_CONSOLE_UART_DEFAULT OR NOT CONFIG_ESP_CONSOLE_UART_BAUDRATE EQUAL 115200
   OR NOT CONFIG_ETH_USE_ESP32_EMAC OR CONFIG_LWIP_IPV6)
    message(FATAL_ERROR "Unexpected Waveshare P4 memory, UART or Ethernet configuration")
endif()
if(NOT IS_ABSOLUTE "${PROBE_ARCHIVE}")
    message(FATAL_ERROR "Set PROBE_ARCHIVE to the cross-built Tor archive")
endif()
# Resolver refusals (#080), entropy (#048), the flash owner (#082) and the lwIP
# counters (#088, netcount.c).
target_link_libraries(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=getaddrinfo,--wrap=lwip_getaddrinfo,--wrap=gethostbyname,--wrap=lwip_gethostbyname,--wrap=gethostbyname_r,--wrap=lwip_gethostbyname_r,--wrap=getnameinfo,--wrap=esp_random,--wrap=esp_fill_random,--wrap=nvs_set_blob,--wrap=nvs_open_from_partition,--wrap=nvs_flash_init_partition,--wrap=nvs_commit,--wrap=esp_partition_write,--wrap=esp_partition_write_raw,--wrap=esp_partition_erase_range,--wrap=tcp_connect,--wrap=udp_send,--wrap=udp_sendto,--wrap=udp_sendto_if,--wrap=udp_sendto_if_src,--wrap=dns_gethostbyname,--wrap=dns_gethostbyname_addrtype")
add_prebuilt_library(tor_archive "${PROBE_ARCHIVE}" PRIV_REQUIRES bootloader_support esp_libc vfs pthread lwip esp_timer esp_hw_support cxx)
target_link_libraries(${COMPONENT_LIB} PRIVATE tor_archive)
