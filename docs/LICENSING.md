# Licenses and source origin

[Documentation](README.md) · [Project home](../README.md) · [Original notices](../NOTICES.md)

SimpleGo Native Tor combines original porting work with upstream software and platform dependencies. Read the license attached to the relevant source together with the repository's existing notices. The project name does not replace those terms.

## Project files

The imported SimpleGo project carries a [GNU Affero General Public License version 3 text](../LICENSE). Its [contribution terms](../CONTRIBUTING.md) identify AGPL-3.0 and the Developer Certificate of Origin. Existing copyright notices, file-specific SPDX identifiers and contribution terms remain in place.

This documentation update does not relicense imported files or replace their notices. The exact original source paths and revisions are recorded in the [transfer manifest](../provenance/transfer.json).

## Upstream and platform components

| Component group | Where to check |
| :--- | :--- |
| Arti source and patches | The retained upstream license files and Arti entries in [NOTICES.md](../NOTICES.md). |
| Patched and unmodified Rust dependencies | The [crate inventory](../provenance/crate-notices.tsv) and individual package licenses recorded in the existing provenance material. |
| SQLite, its Rust bindings and the custom VFS | Their separate source origins and notices in [NOTICES.md](../NOTICES.md). Do not treat them as one license category. |
| ESP-IDF, FreeRTOS and native runtimes | The [native inventory](../provenance/native-notices.tsv) and original notices retained during extraction. |
| Repository artwork | The generation record in [assets/ARTWORK.md](../assets/ARTWORK.md). This record does not amend any software license. |

Arti's primary licensing is MIT or Apache-2.0, with component-specific exceptions. Report #029 records that `equix` and `hashx` were absent from the selected feature graph. That observation applies to the recorded build; changing features or dependencies requires checking the resulting inventory again.

## Traceable extraction

The standalone baseline was extracted from SimpleGo commit `4ee1e391c66a862c43bcc7a1a42eaa3b2624821e`, using Arti commit `1feb307b60d84e6e87d5477728d2465b785e2f42`.

The [transfer manifest](../provenance/transfer.json) records source paths, hashes and commit mappings. The [reproduction record](../provenance/reproduction-029.json) records the independent build checks. See [engineering report #029](https://github.com/IT-and-MORE-Systems/SimpleGo/blob/53254c0d3b382cdb2afce19cfbcf25af1f481474/docs/engineering/outgoing/029-standalone-arti-repository.md) for the documented extraction and dependency review.

When adding a dependency, preserve its original attribution and update the applicable inventory. Do not select a new repository-wide license from a hosting-service template over the existing license files.
