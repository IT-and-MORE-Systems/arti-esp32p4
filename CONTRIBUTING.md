# Contributing to SimpleGo Native Tor

Please follow the [SimpleGo Code of Conduct](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/4ee1e391c66a862c43bcc7a1a42eaa3b2624821e/CODE_OF_CONDUCT.md). Check existing issues and discuss substantial changes before writing code.

## Development setup

The verified workflow uses Windows x64, MSVC, ESP-IDF 6.1.1, Espressif GCC 15.2.0 and Rust nightly-2026-10-19 with rust-src. Follow the [build instructions](README.md#prepare-and-build) to prepare pinned sources, fetch locked dependencies and run the offline build. Use the [focused host checks](README.md#focused-windows-host-checks) for allocator, workload and capture changes. Physical tests require the agreed board and its validated write layout. [Hardware handoff](HARDWARE.md)

## Useful contributions

- Reproduce a profile and report the exact toolchain, source revision and measurements.
- Submit focused platform patches with tests for allocation failures, state ownership, cancellation or storage boundaries.
- Report documentation errors or propose a feature with an example of the expected behavior.

## Pull requests

1. Fork the repository and work on a separate branch. Keep toolchain and dependency changes separate unless your fix requires them.
2. Describe the problem, the change and how you verified it. Identify evidence from source review, compilation, host execution, synthetic replay or a physical device. Omit credentials, private state and server addresses from logs.
3. Use Conventional Commits, for example `fix(runtime): preserve allocation after failed growth` or `docs(build): clarify the first dependency fetch`. Sign off each commit using DCO.
4. Push your branch to your fork and open a pull request.

## Developer Certificate of Origin (DCO)

We use the DCO to ensure contributions can be legally distributed.

### How to Sign Off

Add -s flag to your commits: git commit -s -m "docs(build): clarify the first dependency fetch"

This adds a Signed-off-by line to your commit.

---

## Recognition

Contributors are recognized in release notes and the README contributors section.

## License

By contributing, you agree that your contributions will be licensed under the AGPL-3.0 License.
