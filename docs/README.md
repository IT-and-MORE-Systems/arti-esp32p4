# Documentation

## Start here

SimpleGo Native Tor is an experimental Arti port for ESP32-P4 and ESP-IDF. The current milestone is an independently reproducible offline client constructor and resource laboratory.

| Your goal | Read |
| --- | --- |
| Understand the project and its current capabilities | [Project overview](OVERVIEW.md) |
| Prepare dependencies, build a profile and run the existing checks | [Build instructions](../README.md#prepare-and-build) and [host checks](../README.md#focused-windows-host-checks) |
| Understand the boundary between the port and an application | [Integration notes](../INTEGRATION.md) |
| Review the Waveshare v1.3 hardware result and per-phase resource measurements | [First hardware milestone](../experiments/arti-p4-resources/waveshare.md) |
| Prepare a board and understand the hardware test procedure | [Hardware notes](../HARDWARE.md) |
| See the next engineering milestones | [Roadmap](ROADMAP.md) |
| Find license terms and third-party attribution | [License guide](LICENSING.md), [license](../LICENSE) and [notices](../NOTICES.md) |
| Contribute a change | [Contribution guidance](../CONTRIBUTING.md) |

## Evidence before claims

The documentation distinguishes four kinds of evidence:

- **Source and provenance checks** establish which inputs were transferred and how they relate to upstream Arti and SimpleGo.
- **Host execution** exercises the constructor, state handling, cache behavior and selected failure paths on the development machine.
- **P4 compilation and linking** establish that the selected code can become a complete target image.
- **Hardware execution** established boot behavior, heap and stack reserves, and runtime behavior for Waveshare v1.3 profile C.

Synthetic capture replays test the measurement parser. They are not hardware measurements. A linked client image is not evidence of a Tor connection.

The accepted baseline is recorded in [the transfer manifest](../provenance/transfer.json) and [the independent reproduction record](../provenance/reproduction-029.json). Historical measurements remain tied to their original source revision and build configuration.

## Engineering records

These immutable reports document the work leading to the standalone repository:

| Report | Milestone |
| --- | --- |
| [#025: Embedded state and complete P4 link](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/b289320bd96e78a5b3b98a8c662cde80699ef894/docs/engineering/outgoing/025-arti-embedded-state-and-link.md) | First complete offline constructor image with the RAM state manager. |
| [#027: Runtime and resources](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/4ee1e391c66a862c43bcc7a1a42eaa3b2624821e/docs/engineering/outgoing/027-arti-p4-runtime-and-resources.md) | Comparable platform, runtime and constructor profiles, with a prepared measurement harness. |
| [#029: Standalone repository](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/53254c0d3b382cdb2afce19cfbcf25af1f481474/docs/engineering/outgoing/029-standalone-arti-repository.md) | Independent preparation and two complete constructor links outside the Messenger checkout. |

These historical records may contain German text and workstation-specific evidence paths. The current project documentation is written in English. A path quoted in an engineering record is a record of that build, not a prerequisite for your checkout.

## Keeping documentation useful

When a result changes, update its status, source revision and test conditions together. Keep build instructions consistent with the actual scripts and locked dependencies. Report an unmeasured result as unmeasured, and keep proposed behavior separate from implemented behavior.
