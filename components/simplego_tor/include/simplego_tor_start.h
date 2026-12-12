/**
 * simplego_tor_start.h - Tor's start on a device with little memory (#105)
 *
 * Separate from the frozen transport API v1 (sg_transport.h, simplego_tor.h),
 * which is unchanged. For a device that lends Tor a large block for its start
 * (SimpleGo Phone: the 9 MB shared block, sg_mem_lend), bounds the start's
 * heap, and frees what only the start needed. docs/integration-phone.md
 * describes the sequence.
 *
 * The lend contract
 *   Tor takes the block when it starts (simplego_tor_start, after
 *   simplego_tor_set_lender) and places only buffers in it that are freed
 *   before Tor is ready: the consensus text read from the stored directory,
 *   read buffers of the store, the bodies of directory downloads and the
 *   microdescriptor text of a download. Everything that lives on, and every
 *   allocation after ready, is on the normal heap.
 *   At ready (sgtor_release_start_memory, called by Tor itself) the block is
 *   closed, and given back with lend_return as soon as nothing is left in it.
 *   A start that ends before ready (error, stop, memory ceiling) gives it
 *   back the same way.
 *   reclaim (the device needs the block at once): called on the asking task;
 *   returns at once. Tor cancels the start (its threads stop, the client is
 *   dropped), and calls lend_return from its own task when nothing is left
 *   in the block. Then Tor is off (phase OFF). The device starts it again
 *   with simplego_tor_start() when the block is idle again; that start lends
 *   it again. lend_return is never called while a byte of the block is in
 *   use.
 *
 * Copyright (C) 2026 Sascha Dämgen, IT & MORE Systems
 * SPDX-License-Identifier: AGPL-3.0
 */
#ifndef SIMPLEGO_TOR_START_H
#define SIMPLEGO_TOR_START_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/** The device asks for its block back (see the lend contract). */
typedef void (*simplego_tor_reclaim_cb_t)(void *ctx);

/** The device's block lending, as SimpleGo's sg_mem_lend and
 *  sg_mem_lend_return (same signatures). */
typedef struct {
    /** The block's base and its size in *size, or NULL (not available now). */
    void *(*lend)(size_t *size, simplego_tor_reclaim_cb_t reclaim, void *ctx);
    /** The block goes back (the device zeroes it). Any task. */
    int64_t (*lend_return)(void);
} simplego_tor_lender_t;

/** Set once, before the first simplego_tor_start() (NULL: no lending). The
 *  table must stay valid. */
void simplego_tor_set_lender(const simplego_tor_lender_t *lender);

/** Counts of the lending since boot. */
typedef struct {
    uint32_t lends;          /* starts that got the block */
    uint32_t returns;        /* lend_return calls */
    uint32_t reclaims;       /* reclaim calls while lent */
    uint32_t returns_late;   /* returns more than 3 s after their reclaim */
    uint32_t return_ms;      /* reclaim (or ready) to lend_return, the most recent return */
    uint32_t peak_bytes;     /* most bytes Tor had in the block at once */
    uint32_t placed_bytes;   /* bytes Tor placed in it, all starts */
} simplego_tor_lend_stats_t;
void simplego_tor_lend_stats(simplego_tor_lend_stats_t *out);

/** A ceiling for Tor's normal heap during the start, in bytes (0: none). Set
 *  before simplego_tor_start(). Crossing it stops the start with the status
 *  BLOCKED, reason MEMORY (simplego_tor_status.h) instead of an allocation
 *  failure. The lent block does not count. */
void sgtor_set_start_ceiling(uint32_t bytes);

/** Free what only the start needed and give the lent block back. Tor calls
 *  it at ready itself; returns the normal heap freed, in bytes. */
uint32_t sgtor_release_start_memory(void);

/** Where the stored directory lives: 0 the `tor_dir` flash partition, 1 files
 *  in /sdcard/tor (the device mounts /sdcard), 2 memory only. The default is
 *  the Kconfig choice SIMPLEGO_TOR_DIR_STORE. With 1, a missing or unreadable
 *  card means memory only: a cold start from the network, never a wait. */
void sgtor_set_dir_store(uint8_t kind);

/** #105: new circuits, as Tor Browser's "New identity", from any task: no
 *  current circuit (general or onion service) is given out again, onion
 *  service connections and descriptors are forgotten, and every open stream
 *  ends (SG_STREAM_CLOSED), so the core reconnects its relay on a new circuit;
 *  messages wait in the core's outbox meanwhile. The Guards stay. The PUBLIC
 *  phase goes READY -> RECONNECTING -> READY (never back to the start phases),
 *  and this RECONNECTING is not counted in `reconnects`. 0, or -1 if Tor is
 *  not running. */
int sgtor_new_circuits(void);

#ifdef __cplusplus
}
#endif

#endif /* SIMPLEGO_TOR_START_H */
