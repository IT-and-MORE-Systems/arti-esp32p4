/**
 * simplego_tor.h - the Tor transport of SimpleGo (sg_transport.h, API v1)
 *
 * The transport runs Arti in the same process. The device owns its
 * lifecycle (sg_transport.h, "Lifecycle (C3)"):
 *
 *   simplego_tor_init()      once, before simplego_core_init(); the status
 *                            is SG_TRANSPORT_STATE_OFF
 *   simplego_core_register_tor_transport(simplego_tor_transport())
 *                            before simplego_core_init()
 *   simplego_tor_start()     from sg_platform_t.transport_mode_changed
 *                            (TOR_STRICT); returns at once, Tor starts on
 *                            its own thread from the stored Guard state and
 *                            directory, and status() reports progress
 *   simplego_tor_stop()      from transport_mode_changed (DIRECT); ends
 *                            every stream (read and write then return
 *                            SG_STREAM_CLOSED), cancels opens, stops Tor
 *   simplego_tor_network_changed(up)
 *                            from the device's network events (IP got or
 *                            lost); Tor waits for the link instead of
 *                            failing, and status() shows WAITING_NETWORK
 *
 * Time: Tor starts once sg_time_status() is at least PLAUSIBLE (the same
 * policy as the core's SMP certificate checks); until then status() is
 * SG_TRANSPORT_STATE_WAITING_TIME. The Tor component never sets the clock.
 *
 * Entropy: every random byte of the Tor code comes from sg_entropy_fill()
 * (the device's build renames the Tor archive's esp_fill_random,
 * esp_random and getrandom to simplego_tor_fill_random and friends, which
 * fail closed as sg_entropy.h requires).
 *
 * Names never leave as a DNS query: onion names go to Arti's onion-service
 * client, DNS names and IPv4 literals to an exit, as text.
 *
 * LAB ONLY (#086): the board's Tor client is the #084 lab client.
 *
 * Copyright (C) 2026 Sascha Dämgen, IT & MORE Systems
 * SPDX-License-Identifier: AGPL-3.0
 */
#ifndef SIMPLEGO_TOR_H
#define SIMPLEGO_TOR_H

#include <stdbool.h>
#include <stdint.h>
#include "sg_transport.h"

#ifdef __cplusplus
extern "C" {
#endif

/** Status OFF, nothing running. Returns 0. */
int simplego_tor_init(void);

/** The transport table (static, API version 1). */
const sg_transport_t *simplego_tor_transport(void);

/** Start Tor in the background. 0: started or already running; -1: could
 *  not start the thread (status FAILED). Not from an ISR. */
int simplego_tor_start(void);

/** Stop Tor: streams end (SG_STREAM_CLOSED), opens are cancelled, the
 *  client and its runtime are dropped. Waits at most timeout_ms for the
 *  Tor thread; returns 0, or SG_STREAM_TIMEOUT if it is still finishing. */
int simplego_tor_stop(uint32_t timeout_ms);

/** The station got (true) or lost (false) its IP address. Any task. */
void simplego_tor_network_changed(bool up);

#ifdef __cplusplus
}
#endif

#endif /* SIMPLEGO_TOR_H */
