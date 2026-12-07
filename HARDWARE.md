# Hardware handoff for Phone 15b

**WAITING_FOR_SASCHA_GO.** Sascha has reserved the Guition JC4880P443C_I_W on COM14 for Phone 15b. Until his explicit Go, keep the port closed. This includes serial capture, reset, chip queries, bootloader entry, reads and writes. Source builds, image-file inspection and file-only log replay are available now. COM14 is specific to this reservation.

After Go, identify the expected ESP32-P4 on COM14 with esptool chip identification before any write. Do not scan other ports. After correct identification, the whole flash is authorized for the validated lab image set, including bootloader, partition table and app. Use its recorded full layout. The phone's partition table currently occupies 0x10000. Sascha explicitly waived a backup for this run.

No eFuse writes or settings operations, Secure Boot or flash-encryption changes. C needs no SD. If a later test writes SD, restrict writes to `/sdcard/simplego_tor/` and leave `/sdcard/simplego/` untouched. Limit logs and reports to required image/device identity, status and resource measurements. Exclude keys, Wi-Fi credentials and server addresses.

Report completion or failure promptly to Sascha. His team restores Phone 15b using its own erase/reflash procedure. The laboratory does not restore it. Neither this handoff nor port availability releases the board.

## Additional Waveshare board on COM8

Sascha authorized the complete P4 lab image set for this test on COM8. Chip identification confirmed P4 v1.3. The 8 KiB main stack overflowed during SQLite initialization. The 16 KiB C build passed the on-device run and capture replay. The accepted #033 SQLite image and its recovery archive are retained. COM8 now holds the #035 ordinary NVS reader. It loaded the writer's synthetic state after a reset with zero snapshot-set calls through the instrumented NVS bridge. The dedicated laboratory partition occupies 256 KiB at `0x810000`. [Installed image and reset evidence](docs/engineering/035-durable-state-results.md) · [SQLite recovery artifact](docs/engineering/033-sqlite-hardware-results.md)

COM14 remains reserved for Phone 15b. [Run evidence and build settings](experiments/arti-p4-resources/waveshare.md#recorded-heap-and-stack-measurements)
