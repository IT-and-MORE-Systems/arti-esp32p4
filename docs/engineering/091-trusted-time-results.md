# Engineering Communication #091: Trusted time without the PC

**Does the board start Tor with a trustworthy clock without the PC? Warm: YES. Cold: YES.** No normal run gave the board the PC's time.

| Case | Result |
|---|---|
| Warm starts (D1) | Clock set within 0.14 to 0.42 s of the reference |
| Cold start, empty `tor_state` and `tor_dir` (D2) | Clock set within 5 ms |
| Lab start 1 day in the past or future (D3) | Corrected before Arti was built |
| Soft reset with power on (D4) | The RTC kept the time to within 23 ms; the relays checked it again |
| 2-hour soak (D5) | Within 83 ms of the reference throughout; 28 of 28 streams, two diff updates |

Exit and onion streams passed in every run. Board bootstraps: 9 of 30. No failure repeated a cause.

## 1. Design

**Arti 2.9.0.**
- **Clock skew.** `tor-proto` turns the relay's NETINFO time and the handshake timing into a `ClockSkew`. It is a lower bound with a 2 s dead zone and 1 s resolution, and it is authenticated once `verify()` has checked the certificates and identities.
- **Certificates.** Tor certificates carry only an expiry, checked against the runtime's wall clock. A clock behind never fails one; a clock ahead fails some (`HandshakeCertsExpired`).
- **Guard manager.** `SkewEstimate` takes the mean of at least 8 Guard or fallback observations. It only reports, above 15 min, and corrects nothing.
- **Directory manager.** It accepts a consensus from 1 day before valid-after to 3 days after valid-until. D1 showed the risk: Arti reported "bootstrapped" on a consensus 2.9 h past its valid-until.

**Built** (`p4-tor` `clock.rs`, `timesync.rs`; README of `experiments/arti-p4-time`):
- **Floor.** The provisional clock is the floor: the newest verified valid-after in `tor_state` or `tor_dir`, else the app's build floor. An RTC reading after a soft reset, or a lab start time, may seed it, lifted to the floor. Tor never runs on it.
- **Probe.** Five fallback directories at a time, random from Arti's built-in list, connect through Arti's own `ChanMgr`. That runtime's wall clock is the floor, so certificates are checked against the floor and identities against the built-in ones. Each verified channel gives its `ClockSkew`. Up to four rounds.
- **Rule.** At least 3 distinct relays. Take the median; at least 3, and a strict majority, must lie within 30 s of it. The result must not be below the floor. Handshakes over 10 s do not count. Only then is the platform clock set (`Source::TorVerified`, libc and thus the RTC with it), and only then is Arti built.
- **Window.** After bootstrap, the estimate must lie between valid-after and valid-until of the consensus Arti verified; the floor then rises to that valid-after. A consensus below the floor is refused. Every stream checks again. Otherwise the status is not ready with its reason, and no stream starts.
- **Monotonic clock.** The wall clock is an offset on `Instant`, which is never set.

**A lying relay is bounded as follows.**
- **Who can lie.** Only a channel verified against a fallback's built-in Ed25519 and RSA identity counts. The network can block or delay (at most 10 s, the handshake cap), not forge.
- **A minority of liars.** The median lies between honest values, so the error is at most the honest spread (0.4 to 12.9 s measured). Disagreement gives `inconsistent`.
- **A colluding majority** of the randomly picked fallbacks still cannot go below the floor. Forward it gets no further than the valid-until of a real, authority-signed consensus, at most 3 h after its valid-after, because the window check refuses anything later.
- **Certificates** checked at the floor add only those that expired after it, which needs the relay's old keys.

## 2. Clock error (board, live Tor over Ethernet; reference: the runner's PC clock at line arrival)

| Run | Start | Floor behind | Sources (agree) of tried, spread | Error at set / ready / later (ms) | Ready after start | Streams |
|---|---|---|---|---|---|---|
| d1-warm1 | floor | 5.9 h | 4 (4) of 5, 12.9 s | −139 / −166 / −93 | 96.5 s, 51 s of it waiting: consensus past valid-until | 2 of 2 |
| d1-warm2 | floor | 2.0 h | 5 (5) of 5, 0.8 s | −405 / −421 / −352 | 87.7 s, 51 s of it waiting: snapshot below floor | 2 of 2 |
| d3-past | lab −1 day → floor | 1.0 h | 4 (4) of 5, 0.8 s | −346 / −369 / −299 | 38.2 s | 2 of 2 |
| d3-future | lab +1 day | 1.1 h | 3 (3) of 5, 0.6 s | +230 / +209 / +273 | 45.7 s | 2 of 2 |
| d4-reset, before | floor | 1.1 h | 2 of 5, then 6 (6) of 5 + 5 | +75 / +23 / +128 | 68.9 s | 2 of 2 |
| d4-reset, after | RTC, 23 ms from the estimate | 1.1 h | 5 (5) of 5, 0.5 s | +92 / +73 / +146 | 35.7 s | 2 of 2 |
| d2-cold1 | build floor | 8.2 h | 4 (4) of 5, 0.5 s | +5 / −52 / +51 | 64.4 s (bootstrap 52.3 s, new Guards) | 2 of 2 |
| d5-soak, 2 h | floor | 1.2 h | 5 (5) of 5, 0.4 s | +13 / −38 / below | 37.2 s | 28 of 28, one retried |
| d1-warm3-t2 | floor | 1.3 h | 4 (4) of 5, 0.7 s | +54 / +19 / +100 | 44.8 s | 2 of 2 |

D5, every 10 min after ready: +67, +55, +43, +30, +17, +5, −8, −20, −33, −45, −58, −70, −83 ms. That is a steady −21 ppm. The status was ready at all 120 minute ticks.

The probe took 0.9 to 2.7 s, or 10 s when a fallback did not answer. NETINFO has 1 s resolution, hence the ±0.5 s. Long rows (set, ready) read up to 0.1 s low because of the UART line time.

## 3. Attack tests (C: PC twin, live fallbacks; `evidence/twin-090.json`; unit tests `clock090.rs` 5 of 5)

| Test | Result |
|---|---|
| C1: lies of +6 h and −6 h | Round 1, 3 sources with both liars: `inconsistent`, nothing set. Round 2: 8 sources, 6 agree, error −102 ms; ready, streams passed |
| C2: 2 sources | `too few authenticated relays (2 of 3)`; Tor client never built; 0 streams; only the 2 probe connects |
| C2: 5 sources, lies +6 h, −6 h, +6 h | `relays inconsistent (2 of 5 within 30 s of the median)`; Tor never built; 0 streams |
| C3: consensus with valid signatures 9 h below the floor (from #088), lab start 12 h back | Start lifted to the floor. Arti loaded the old consensus and reported bootstrapped, but the status said `consensus valid-after 32400 s below the floor`. The clock stayed at the relay estimate; ready only with a fresh consensus 2 s later |

Two earlier C2 attempts missed their case and stay in the evidence: observations add up across rounds, and two fallbacks did not answer.

## 4. Small items (E)

- **zstd room.**
  - **What the objects show.** The real frames (#086 G2) carry no content size. For a diff, 8 times the input is 2.33 times the text; for a full consensus it is 1.76 times, against zstd's bound of 1.07. Taken literally, the rule would reserve 2.46 MB more for a full consensus.
  - **What `t2` does.** It reserves the smaller of the two first, and the bound only when 8 times was smaller and too small. Tests: exact output, limit − 1 refused, broken input refused, a high ratio takes the bound.
  - **On the board.** `t1` (all runs but the last) reserved 8 times first. In D5 the microdescriptors came as `x-zstd` at ratios of 3.5 and 4.5; the first room always sufficed and the Tor heap rose 23 and 28 KB. Consensuses came as `x-tor-lzma`.
- **Diff off the executor.** The diff now runs on a blocking task: 9.1 and 9.4 s in D5.
  - **Streams.** An exit stream started as each diff began finished in 0.98 and 1.09 s.
  - **Timers.** A 100 ms heartbeat ran at most 247 ms late, the 1 s watcher at most 202 ms late.
  - **Still on the executor.** The watcher's overall maximum, 1.46 s at start, comes from the consensus parse, which still runs there.

## 5. Open

- **Stale snapshot.** By the window rule, a warm start with a stale snapshot waits for a fresh consensus (51 s in D1).
- **Drift.** After start nothing re-estimates the clock. At −21 ppm it drifts about 1.8 s a day. Candidate: a probe every few hours, or Guard NETINFO through a channel manager hook.
- **Probe connections.** The probe makes 3 to 5 TLS connections to fallback directories at every start, which stock Arti does not.
- **Executor.** The consensus parse (about 12 s per update) is still on the executor thread.
- **libc clock.** Arti's status text reads libc directly: the estimate on the board, the PC's clock on the twin.

## 6. Flash method

`run090.py install` (`board090.py`, esptool 5.7.0 from the ESP-IDF 6.1 Python environment) writes only the partition table (0x8000) and the app (0x10000): a normal app flash, no chip erase. Images `t1` (app SHA-256 `daf0e1117425cd6f…`) and `t2` (`005a177f48bb9cfa…`). Before and after every step the runner checks the chip (ESP32-P4 v1.3), the private base MAC, the 32 MiB flash, and `nvs_keep`, `phy_init` and the core's NVS against private backups (identical to those of #088). All checks passed. `tor_state` and `tor_dir` were erased once, for d2-cold1; the earlier Guard state is backed up privately. No eFuse, Secure Boot or flash encryption change. Ethernet was the only uplink. COM14 was never opened.

## Note (2026-12-10)

The 51 s wait in d1-warm2 is a defect, not the window rule. After d1-warm1 fetched a fresh consensus at bootstrap, the floor rose to its valid-after, but the snapshot in flash kept the old consensus: the snapshot thread counted the loaded slot as a save and missed the consensus of the bootstrap. The next start then found its stored consensus below the floor and waited for a fresh one. Added on review in [#092](092-desk-headless.md); fixed there (the floor rises in flash only with the snapshot that holds the consensus, and every new consensus is saved, the one of the bootstrap too).
