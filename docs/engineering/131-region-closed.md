# #131 - Code only: no foreign allocation can reach Tor's region; secure wipe of the region

Time limit: 1 hour 30 minutes wall clock. When reached, stop, commit what you have and report.
This session writes code and runs host tests only. No board, no COM8, no COM14. No archive.

Branch feat/one-region (draft PR #42, head 629be53c); commit there. No merge.

## Context (master review of #130)

- sg_tor_arena.c registers the region with caps {MALLOC_CAP_PID7, 0, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT | MALLOC_CAP_32BIT}. So any plain SPIRAM, 8BIT or 32BIT request of the device falls into Tor's region as a last resort. Asking the Phone and the read-only SimpleGo core (about 98 plain SPIRAM requests) to add MALLOC_CAP_DEFAULT is not acceptable as the fix.
- The Phone's Deactivated lock zeroes Tor's memory after Tor's stop has returned (a security feature). docs/integration-phone.md section 27 now tells the Phone not to zero the region. A security feature may not be lost.

## Steps

1. Foreign allocations: make it impossible, by construction, for any allocation that does not ask for Tor's own cap to land in the region. Investigate in ESP-IDF 6.1.1's source and report with references:
   a) whether esp_pthread and FreeRTOS accept a stack_alloc_caps without SPIRAM, 8BIT and 32BIT (only Tor's own cap), with the region registered under Tor's own cap alone;
   b) if not, creating Tor's threads with stacks taken from the region directly (for example static tasks or a pthread stack hook) so the region needs no generic caps;
   c) any other way that holds without changes in the device's code.
   Build the best working option. If none works, stop and report the options with their costs; do not ship a partial fix.
2. Secure wipe: a public call (additive) that, after Tor's stop has returned, overwrites every free byte of the region with zeros without breaking the heap's own metadata, and reports the bytes wiped and anything of Tor's still allocated. Tor's stop leaves nothing of Tor's allocated in the region except documented boot-time statics; list them and their size. Update section 27: the Phone calls this instead of zeroing the region itself.
3. Instrumentation for the board session: stack high-water mark per Tor thread (report only, do not shrink stacks), and the region's overhead (heap metadata and fragmentation) next to Tor's bytes.
4. Host tests: a foreign request (plain SPIRAM, 8BIT, 32BIT, DEFAULT) with the normal heap exhausted never lands in the region; the wipe leaves the region usable for the next start and leaves no non-zero free byte; the #130 tests; side-by-side suite (0 differences); regression suite #103 to #130 run serially; tor-dirmgr, tor-consdiff, tor-dirclient.
5. Rebuild the desk lab image as r131a (settings as r130a) and stop. Do not flash.

## Rules

- Every security check stays exactly as in stock Arti; request headers byte-identical.
- Public headers only additive. The SimpleGo core stays read only.
- No stored directory files, compact files, keys, guard state, relay ids, addresses or captures in the repo, logs, reports or prompts.
- Lab features never in the archive's default path.
- experiments/arti-p4-warm/upstream/0001-dirmgr-hash-the-signed-part-through-directory-signature.patch stays where it is.
- Privacy check on the diff before every push.

## Report back, short

The option chosen for step 1 with the ESP-IDF references, the wipe call and its guarantees, the boot-time statics left in the region, host test results, r131a path and hash, time used.
