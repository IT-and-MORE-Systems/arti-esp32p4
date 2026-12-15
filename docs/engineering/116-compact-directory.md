# #116 - Compact directory for the Phone: design study with numbers (no board)

Time limit: 3 hours wall clock. When reached, stop, commit what you have and report. No board run, no flash, COM8 stays held in the ROM loader.

## Context

- main is c6e37beb (archive 0.115.0). Phone 19v (comm-037-result) on the real Phone with the 7 MiB region: Tor needs 10 to 12 MB outside the region (cold 12.1, warm 10.4, refresh 11.1, rest 8.6 MB); the Phone has about 10.8 MB outside the region. Cold start, start after use and refresh abort there.
- Sascha decided (2026-12-15 17:57, "1+2"): Tor's memory is fixed at its source. Target from the Phone chat: all of Tor's PSRAM, thread stacks included, in one fixed region of at most 8 MB, in every case (cold, warm, refresh, rest); no abort, BLOCKED_MEMORY when short; region free as one block after a stop.
- Proposed design (to assess, not to build yet): after all checks, convert consensus and microdescriptors into one compact, sorted, fixed-layout table behind tor-netdir's NetDir / Relay interface; no consensus text kept in RAM; diffs applied by streaming from SD to SD; parsing in bounded batches; all Tor PSRAM in one region with Tor's own allocator.
- Hard constraint: every security check stays exactly as in stock Arti (signatures, digests, validity periods, Guard logic, path selection, vanguards, onion service client). Path selection code must not change; only the representation behind NetDir / Relay.

Deliverable: docs/engineering/116-compact-directory-design.md with numbers, plus any host-only measurement code in the lab (never in the archive).

## Steps

1. API map: list every method of NetDir, Relay, and any type they hand out (router status, microdescriptor, family, policy, protocols, HSDir ring, weights, SRV) that tor-circmgr, tor-guardmgr, tor-hsclient, vanguards and tor-dirmgr use in our build. For each: what data it needs, and whether a compact view can answer it identically. Name every call site that reaches through to raw document types (for example low-level details) and would need a change.
2. Compact layout: propose the per-relay record (fields, sizes, encodings), the deduplicated side tables (families, policies, protocols), and the indexes needed (rsa id, ed id, md digest, HSDir ring). Give bytes per relay and total.
3. Measure on a real directory: from a stored directory copy in the private lab area (never in the repo), build the compact form on the host and report its exact size, and the size of stock Arti's NetDir for the same directory (heap measured, not estimated).
4. Differential test design: how to prove that every accessor returns identical values and that weighted selection (Guard, middle, exit, HSDir) gives the same results as stock Arti. Build a first version on the host if time allows.
5. Streaming: how a consensus diff can be applied SD to SD with bounded RAM (line index of the base, streamed digest check) and how the consensus and microdescriptors can be parsed in bounded batches while keeping Arti's checks (whole-document signature digest computed streaming). Name what tor-netdoc and tor-consdiff need for that.
6. Download window: measure the decoder window actually needed for today's consensus with the encodings caches send to our byte-identical request (xz, zstd if offered), and the deflate-only alternative. State the memory difference and what the request header change would mean (fingerprinting), without changing anything.
7. Region: how all of Tor's PSRAM, thread stacks included (static task creation from the region), can come from one region with Tor's allocator; what must stay outside (internal RAM, lwIP buffers) and how much.
8. Footprint estimate per case (cold with each window option, warm, refresh, rest), stacks included, with the basis for each number.
9. Effort: the steps to build it, in order, with a size estimate each, and what it costs to merge future Arti releases (how many upstream files we would carry changes in).

## Rules

- Read and measure only. No change to the archive, no board, no change to main.
- No stored directory files, guard state, addresses, keys or captures in the repo, logs, reports or prompts. Directory copies only in the private lab area.
- Name uncertainty honestly; no invented numbers.
- Branch docs/116-compact-directory, draft PR, report as above, assignment archived as 116-compact-directory.md, privacy check on the diff. Do not merge.

## Report back

API map summary, compact size measured against stock NetDir, differential test plan (and whether a first version runs), streaming plan, window numbers, region plan, footprint per case, effort and merge cost, time used, PR link.
