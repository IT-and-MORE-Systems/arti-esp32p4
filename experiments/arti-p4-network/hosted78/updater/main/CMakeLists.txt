# generate.py --updater places the checked co-processor image next to the
# project; a path relative to this file also works in the requirements scan.
set(C6_IMAGE "${CMAKE_CURRENT_LIST_DIR}/../c6_image.bin")
idf_component_register(SRCS "updater.c"
                       PRIV_REQUIRES espressif__esp_hosted esp_app_format bootloader_support mbedtls
                                     esp_timer esp_event esp_system nvs_flash
                       EMBED_FILES "${C6_IMAGE}")
# The updater never touches P4 storage: every NVS entry point the probe
# images guard is refused and counted.
target_link_libraries(${COMPONENT_LIB} INTERFACE
    "-Wl,--wrap=nvs_set_blob,--wrap=nvs_open_from_partition,--wrap=nvs_flash_init_partition,--wrap=nvs_commit")
