# Hardware handoff

Sascha reports the Guition JC4880P443C_I_W on COM14 available for a separate board-specific Tor test. The #038 assignment used COM8 exclusively. The phone test requires validated Guition images and a separate handoff. Report its completion or failure to Sascha so the phone team can restore the firmware and continue with Phone 17.

For that separate test, identify the expected ESP32-P4 on COM14 with esptool chip identification before any write. Do not scan other ports. After correct identification, the whole flash is authorized for the validated lab image set, including bootloader, partition table and app. Use its recorded full layout. The phone layout described in the original handoff places its partition table at 0x10000. Sascha explicitly waived a backup for this run.

No eFuse writes or settings operations, Secure Boot or flash-encryption changes. C needs no SD. If a later test writes SD, restrict writes to `/sdcard/simplego_tor/` and leave `/sdcard/simplego/` untouched. Limit logs and reports to required image/device identity, status and resource measurements. Exclude keys, Wi-Fi credentials and server addresses.

Report completion or failure promptly to Sascha. His team restores the phone using its own erase/reflash procedure. The laboratory does not restore it. Availability for that separate test does not reserve COM14 for work on COM8.

## Additional Waveshare board on COM8

After #052, COM8 again holds the #049 ordinary stateless image at 0x10000. Recovery verified the application and a second independent readback verified the known layout and all 262,144 Guard bytes against both the pre-#052 backup and the accepted #049 reference. Active revision remains 42. The installed C6 firmware supported station mode over SDIO and was left in place. [Network results and matched images](docs/engineering/053-network-channel-results.md)

COM8 holds the #049 ordinary stateless platform probe on the Waveshare ESP32-P4 v1.3 with 32 MiB flash. The installed factory application at 0x10000 has SHA-256 211880ef7e9971d380739f13a229b12035b9583be56bb1e7d7fdabb663dce4b6. Its matched ELF has SHA-256 1de912305670ddcffde4be32695083fec5fe4dfb40069ee58471241723ec5d3f. Both the measured run and the final post-readback boot passed. The private 256 KiB partition at 0x810000 matched its pre-#048 contents byte for byte. Its active Guard revision is 42. The #049 private reference is D:/p48-com8/private-before.bin. The existing bootloader and partition table remain installed. [Platform results](docs/engineering/049-platform-services-results.md) · [Matched images](experiments/arti-p4-platform-services/evidence/049-targets.zip)

The #045 ordinary recovery application is D:/s45/matched/ordinary/arti_runtime_probe.bin, SHA-256 ec5e2d40048357d567c6e5887bbbe83cf2ab3e785042bd4797e89260498b2140. Booting that application performs six Guard and six typed timeout writes. The #049 handoff leaves the regular platform probe installed.

The #043 ordinary recovery application remains at `D:/s43/matched/ordinary/arti_runtime_probe.bin`, SHA-256 `dacbd175fd9b85941b6469a9736970177f2f118550a928cf027521f752480cb3`. Its last measured revision was 36. The #045 installation replaced only the factory application. [Historical #045 measurements](docs/engineering/045-pr5-runtime-review-results.md)

The private verified pre-migration partition dump is `D:/s43ev/preserve/private-tor-state.bin`, SHA-256 `3dcde9d3ddafdda7d3908c6e4935f682069aa60dd582d192a0dce29695e0950b`. The preceding #039 ordinary application and its recovery artifacts remain available. The explicit migration reduced one padding record and updated the synthetic Guard address in the existing namespace. The bootloader and partition table matched the previous layout. Only the factory application was reflashed. [Historical #043 images and UART evidence](docs/engineering/043-client-state-runtime-results.md) · [Previous image and recovery chain](docs/engineering/039-guard-commit-results.md)

The Windows Mobile Hotspot campaign spent all ten local admissions on COM8. The corrected canonical image authenticated locally and reauthenticated after pending loss. The authenticated-loss replacement timed out in TLS. Both stress profiles returned promptly under cancellation and failed the unrelated I/O check. Four hotspot ingress captures qualified. The handoff image is ordinary stateless #049. The final recovery section records independent image and full Guard readback and the matched boot. [Report #059](docs/engineering/059-local-hardware-results.md)
