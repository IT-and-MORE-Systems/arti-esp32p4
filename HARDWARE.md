# Hardware handoff

Sascha reports the Guition JC4880P443C_I_W on COM14 available for a separate board-specific Tor test. The #038 assignment used COM8 exclusively. The phone test requires validated Guition images and a separate handoff. Report its completion or failure to Sascha so the phone team can restore the firmware and continue with Phone 17.

For that separate test, identify the expected ESP32-P4 on COM14 with esptool chip identification before any write. Do not scan other ports. After correct identification, the whole flash is authorized for the validated lab image set, including bootloader, partition table and app. Use its recorded full layout. The phone layout described in the original handoff places its partition table at 0x10000. Sascha explicitly waived a backup for this run.

No eFuse writes or settings operations, Secure Boot or flash-encryption changes. C needs no SD. If a later test writes SD, restrict writes to `/sdcard/simplego_tor/` and leave `/sdcard/simplego/` untouched. Limit logs and reports to required image/device identity, status and resource measurements. Exclude keys, Wi-Fi credentials and server addresses.

Report completion or failure promptly to Sascha. His team restores the phone using its own erase/reflash procedure. The laboratory does not restore it. Availability for that separate test does not reserve COM14 for work on COM8.

## Additional Waveshare board on COM8

COM8 holds the #045 ordinary open-existing image on the Waveshare ESP32-P4 v1.3 with 32 MiB flash. Its application SHA-256 is `ec5e2d40048357d567c6e5887bbbe83cf2ab3e785042bd4797e89260498b2140`. The measured run finished at Guard fixture revision 42. Each ordinary reset performs six Guard and six typed timeout writes in the dedicated 256 KiB partition at `0x810000`.

The #043 ordinary recovery application remains at `D:/s43/matched/ordinary/arti_runtime_probe.bin`, SHA-256 `dacbd175fd9b85941b6469a9736970177f2f118550a928cf027521f752480cb3`. Its last measured revision was 36. The #045 installation replaced only the factory application. [Current installed image and measurements](docs/engineering/045-pr5-runtime-review-results.md)

The private verified pre-migration partition dump is `D:/s43ev/preserve/private-tor-state.bin`, SHA-256 `3dcde9d3ddafdda7d3908c6e4935f682069aa60dd582d192a0dce29695e0950b`. The preceding #039 ordinary application and its recovery artifacts remain available. The explicit migration reduced one padding record and updated the synthetic Guard address in the existing namespace. The bootloader and partition table matched the previous layout. Only the factory application was reflashed. [Historical #043 images and UART evidence](docs/engineering/043-client-state-runtime-results.md) · [Previous image and recovery chain](docs/engineering/039-guard-commit-results.md)
