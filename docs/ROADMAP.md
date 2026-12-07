# Roadmap

## Milestones with observable results

This roadmap describes the intended development sequence. It is not a release schedule or a promise that the original resource targets have been met. Each milestone needs evidence tied to a source revision, build configuration and test environment.

The accepted starting point is [report #029](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/53254c0d3b382cdb2afce19cfbcf25af1f481474/docs/engineering/outgoing/029-standalone-arti-repository.md): an independently prepared and linked offline constructor, with host checks and reproducible provenance.

**Network channel milestone.** Waveshare COM8 authenticated a Tor link-v5 channel and rejected an incorrect expected identity. Local station loss retired pending and authenticated operations. Fresh TLS succeeded after reassociation, while replacement channel authentication and independent board-wide packet capture remain open. Next, connect directory acquisition and circuit construction to durable Guard admission, an explicitly scoped fallback-directory path, the platform clock and entropy, and measured directory memory. [Engineering Communication #053](engineering/053-network-channel-results.md)

## 1. Execute the laboratory on a P4

**Completed for profile C on Waveshare ESP32-P4 v1.3.** The offline constructor and resource workload passed. Profiles A and B have matched build evidence. [Measured phases, image hashes and validator result](../experiments/arti-p4-resources/waveshare.md)

Use the matching board configuration for further device runs. Follow [HARDWARE.md](../HARDWARE.md) for the device procedure and authorization requirements.

Record successful boot, chip revision, clock settings, image identity, PSRAM configuration and measurement phases. Measure internal and external heap use, largest free blocks, allocation failures, stack reserves and behavior across repeated workload cycles. Verify the prepared timer and two-core concurrency checks on the device.

**Completion evidence:** captured device output and resource results for the tested image set. Results from a separate development board remain distinct from later measurements in the complete phone.

## 2. Reduce the measured footprint

**Completed for the opt-in Waveshare SQLite variant.** Removing FTS3/4, FTS5 and RTree saved 363,872 application bytes. The host storage checks, device workload and independent replay passed. [Hardware measurements](engineering/033-sqlite-hardware-results.md)

Revisit allocation thresholds and runtime configuration when hardware measurements identify a specific constraint. Keep host preparation, source changes and board settings distinguishable in comparisons.

**Completion evidence:** a measured reduction with unchanged required behavior. Removing optional features does not imply that the entire SQLite footprint can be removed.

## 3. Establish persistent state and trusted platform services

The Waveshare offline client owns one Guard manager, one Pareto timeout estimator and a bounded persistence coordinator. The #043 candidate exercised six simultaneous local operations while both component types performed changed NVS writes. Across two COM8 boots, all 24 cancellations overlapped flash I/O and completed within 19.581 ms of their planned time. The #045 follow-up fixes maintenance timer starvation and orders final Guard persistence through the monitor queue. Its ordinary COM8 image completed all twelve changed writes with a maximum planned cancellation time to waiter completion of 18.919 ms. The follow-up review accepted both fixes in PR #5. [Review closure](engineering/047-pr5-review-closure-results.md) · [Runtime corrections and current measurements](engineering/045-pr5-runtime-review-results.md) [Client runtime measurements](engineering/043-client-state-runtime-results.md) · [Earlier Guard gate](engineering/039-guard-commit-results.md) · [Durable restart](engineering/035-durable-state-results.md)

The #049 offline platform probe routes hardware entropy through startup and continuous health checks. Its platform clock advances explicit UTC against monotonic time and gates the offline runtime and SQLite calendar reads. COM8 passed both regular and injected-fatal tests with the accepted Guard fixture preserved. PR #6 review accepted the offline platform services. Live networking and TLS, phone-core integration and production cold-boot trust remain open. [Review closure](engineering/051-pr6-review-closure-results.md) [Platform services and measurements](engineering/049-platform-services-results.md)

**Completion evidence:** targeted failure and restart tests, documented ownership rules, and explicit behavior when storage, entropy or trusted time is unavailable.

## 4. Bring up Tor networking

Integrate and exercise the real socket and TLS providers. Verify directory acquisition, signature checks, Guard handling and circuit establishment. Keep the port aligned with Arti's path-selection and protocol behavior.

Then demonstrate both intended stream types: a v3 onion-service connection and an ordinary hostname connection through a Tor exit. Account for memory and latency during bootstrap, directory updates and circuit construction.

**Completion evidence:** repeatable live bootstrap and stream tests, with measured resource use and no direct application connection or local DNS fallback.

## 5. Integrate with SimpleGo and exercise failures

Implement the application adapter against SimpleGo's frozen transport, entropy and time contracts. Preserve stream isolation between relays, bounded cancellation and explicit connection lifecycle handling.

Exercise WLAN loss, reconnect, cancellation and repeated opening and closing of streams. Measure the combined firmware while the interface and Messenger workloads are active. Complete an invitation, handshake and bidirectional message exchange through both an onion-only relay and an ordinary relay reached through Tor.

**Completion evidence:** application-level acceptance tests, packet-capture evidence for strict routing, and measured memory, flash and startup costs in the actual phone configuration.

## Whole-device security assurance

**Future product milestone.** Complete the initial whole-device security-assurance backlog before a production security release. Track completion and outstanding findings at the product level. After the initial milestone, keep security maintenance active throughout the declared product support period. Engineering Communication #052 continues to use its assigned network-channel acceptance criteria.

## Further work

Bridges and pluggable transports are later goals. Security review, compatibility maintenance and dependency updates continue throughout development. Production readiness requires a separate assessment supported by the completed behavior and measurements.
