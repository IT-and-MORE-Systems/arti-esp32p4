# Hardware handoff

Sascha reports the Guition JC4880P443C_I_W on COM14 available for a separate board-specific Tor test. The #038 assignment used COM8 exclusively. The phone test requires validated Guition images and a separate handoff. Report its completion or failure to Sascha so the phone team can restore the firmware and continue with Phone 17.

For that separate test, identify the expected ESP32-P4 on COM14 with esptool chip identification before any write. Do not scan other ports. After correct identification, the whole flash is authorized for the validated lab image set, including bootloader, partition table and app. Use its recorded full layout. The phone layout described in the original handoff places its partition table at 0x10000. Sascha explicitly waived a backup for this run.

No eFuse writes or settings operations, Secure Boot or flash-encryption changes. C needs no SD. If a later test writes SD, restrict writes to `/sdcard/simplego_tor/` and leave `/sdcard/simplego/` untouched. Limit logs and reports to required image/device identity, status and resource measurements. Exclude keys, Wi-Fi credentials and server addresses.

Report completion or failure promptly to Sascha. His team restores the phone using its own erase/reflash procedure. The laboratory does not restore it. Availability for that separate test does not reserve COM14 for work on COM8.

## Additional Waveshare board on COM8

COM8 holds the #039 ordinary open-existing image for the Waveshare ESP32-P4 v1.3, 32 MiB flash. Its application SHA-256 is `c94b742f1a6974656d8600065b15f53fc0536f973db1bad1ada3dc56fedebd0b`. The two measured boots advanced the synthetic Guard fixture through revision 24. Each ordinary reset runs twelve further changed replacements. The dedicated 256 KiB partition starts at `0x810000`. The private pre-initialization dump and the #035 recovery image are documented in the report. Earlier #033, #035 and #037 archives are retained. The firmware remains offline. [Installed images and measured cancellation](docs/engineering/039-guard-commit-results.md) · [Previous durable-state image](docs/engineering/035-durable-state-results.md) · [SQLite recovery archive](docs/engineering/033-sqlite-hardware-results.md)
