# Project overview

## Tor client engineering on a microcontroller

SimpleGo Native Tor explores running Arti directly on ESP32-P4 with ESP-IDF. Its intended application is a standalone communication device that can reach Tor onion services and ordinary servers through Tor without an external Tor appliance.

The project is developed for SimpleGo and maintained as an independent port. Applications will retain responsibility for their own protocols, user interfaces and device lifecycle. The port provides the platform work needed to bring Arti into that environment.

**Current scope: an experimental offline client constructor and resource laboratory.** The offline constructor and resource workload passed on Waveshare ESP32-P4 v1.3. Live Tor bootstrap and relay streams remain pending. [Hardware report](../experiments/arti-p4-resources/waveshare.md)

## What exists today

The standalone preparation chain preserves four experiments:

| Directory | Role |
| --- | --- |
| `experiments/arti-p4/` | Rust and platform compatibility work. |
| `experiments/arti-p4-storage/` | Private directory-cache and SQLite adaptation. |
| `experiments/arti-p4-device/` | Explicit device state and the offline constructor. |
| `experiments/arti-p4-resources/` | Allocation policy, workload and resource measurement tools. |

Their ordered patches and locked dependencies are part of the reproducible baseline. Upstream Arti is pinned to commit [`1feb307b60d84e6e87d5477728d2465b785e2f42`](https://gitlab.torproject.org/tpo/core/arti/-/commit/1feb307b60d84e6e87d5477728d2465b785e2f42).

The verified Windows build environment uses ESP-IDF 6.1.1, Espressif GCC 15.2.0 and Rust `nightly-2026-10-19` with `rust-src`. The Rust target is `riscv32imafc-esp-espidf`. Follow the [build instructions](../README.md#prepare-and-build) for the actual preparation commands and first-time dependency fetch.

## The current laboratory

| Component | Role in the offline laboratory |
| --- | --- |
| Arti client constructor | Creates the specialized client exercised by the workload. |
| ESP-IDF and Rust runtime | Provides scheduling, timers, concurrency and allocation integration. |
| RAM client state | Exercises ownership, replacement and readback without persistent device storage. |
| RAM directory cache | Exercises the private SQLite cache and transaction behavior. |

The offline profile exercises the real specialized constructor, state ownership, cache operations, timers and concurrency. The target integration includes explicit allocation policies for internal memory and PSRAM. Network operations are rejected by the offline construction path; the current laboratory does not start Wi-Fi or bootstrap Tor.

RAM client state enables this bounded experiment. Persistent Guard state and its failure behavior must be implemented before a live Tor client is enabled. The [integration notes](../INTEGRATION.md) describe the application boundary and the intended platform responsibilities.

## What the measurements establish

[Engineering report #029](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/53254c0d3b382cdb2afce19cfbcf25af1f481474/docs/engineering/outgoing/029-standalone-arti-repository.md) records two complete profile-C links from independent laboratories, including one using a newly populated Cargo cache.

| Measurement | Existing cache | Newly populated cache |
| --- | ---: | ---: |
| Application image | 2,624,320 bytes | 2,624,000 bytes |
| Static internal RAM | 115,492 bytes | 115,492 bytes |

The 320-byte image difference is attributed to embedded build paths and flash constants. It is not a measured runtime optimization. These figures describe the entire standalone laboratory image, not the additional memory required by the Messenger firmware. The Waveshare hardware report records heap, stack and placement observations for its own ELF.

Host tests cover state replacement, ownership, SQLite rollback and selected allocation failures. Synthetic replays validate capture processing. Neither substitutes for executing the image on a P4.

## Where this is going

The [roadmap](ROADMAP.md) follows measurable milestones: hardware execution, memory reduction, persistent state and trusted platform services, then Tor bootstrap and application streams. Onion-service access, exit connections and integration into SimpleGo remain development goals.

Source licenses and third-party notices are preserved separately. Read [NOTICES.md](../NOTICES.md) alongside the [project license](../LICENSE) before reusing or distributing components.
