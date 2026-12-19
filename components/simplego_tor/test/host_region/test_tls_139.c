/*
 * test_tls_139.c - #139: a Rust thread's handle on ESP-IDF's thread-specific
 * data, with and without sg_tor_tls.c.
 *
 * Built from ESP-IDF 6.1.1's own pthread_local_storage.c (its pthread_key_*
 * and pthread_get/setspecific renamed __real_*, as the image's --wrap sees
 * them; its pthread_internal_local_storage_destructor_callback is what
 * pthread_exit runs, pthread.c). Rust std (nightly-2026-10-19) on a target
 * without target_thread_local is modelled call for call:
 *   thread/current.rs  set_current: guard::enable(), then CURRENT.set(handle);
 *                      drop_current: CURRENT.get() > DESTROYED -> set DESTROYED, drop.
 *   thread_local/guard/key.rs  CLEANUP (with destructor): DEFER -> set RUN; RUN -> rt::thread_cleanup.
 *   thread_local/os.rs  Storage: value boxed under a key with destroy_value
 *                      (set 1, drop, set NULL, guard::enable()); LocalPointer: key without destructor.
 *   thread/current.rs id (32-bit): ID0, ID32 without destructor.
 * A handle holds two references (the JoinHandle's and CURRENT's) and its
 * Parker (a condvar and a lazily made mutex on the board: counted here as
 * handle_live). Every allocation of ESP-IDF's code and sg_tor_tls.c is counted.
 *
 * Mode "idf": the model calls ESP-IDF's functions directly (the image before
 * r139a). Expected: the handle stays (the leak of #136 to #138), one per thread.
 * Mode "wrap": the model calls __wrap_* (sg_tor_tls.c). Expected: every handle
 * dropped at its thread's end, 0 bytes and 0 blocks left per cycle, the table
 * freed on its own task. Also: a FreeRTOS task (not a pthread) ends through the
 * idle task's deletion callback: its table is freed there, not kept by the idle task.
 *
 * Mode "keys" (#150): as "wrap", and every start (cycle) also makes three keys
 * of its own (two without a destructor, one with destroy_value), which its
 * threads use; two threads that live across the cycles (the app's, which stops
 * Tor and deletes the start's keys, and another one) set a value under one of
 * them. Expected: handles 0, and the blocks of ESP-IDF's file and sg_tor_tls.c,
 * the key count and the tables live flat after cycle 1 for twenty cycles; no
 * spill. Also printed: whether a persistent thread that did not delete the key
 * sees its old value under the next start's key (ESP-IDF reuses key numbers and
 * keeps values of deleted keys, as its pthread_key_delete says).
 *
 * SPDX-License-Identifier: AGPL-3.0
 */
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "freertos/task.h"

typedef unsigned int pthread_key_t;
/* ESP-IDF's (renamed) and sg_tor_tls.c's */
int __real_pthread_key_create(pthread_key_t *, void (*)(void *));
void *__real_pthread_getspecific(pthread_key_t);
int __real_pthread_setspecific(pthread_key_t, const void *);
int __real_pthread_key_delete(pthread_key_t);
int __wrap_pthread_key_create(pthread_key_t *, void (*)(void *));
int __wrap_pthread_key_delete(pthread_key_t);
void *__wrap_pthread_getspecific(pthread_key_t);
int __wrap_pthread_setspecific(pthread_key_t, const void *);
void pthread_internal_local_storage_destructor_callback(TaskHandle_t handle);
size_t sgtor_tls_stats(int64_t *out, size_t n);

struct host139_task host139_tasks[64];
int host139_cur;

/* the counted heap of ESP-IDF's file and sg_tor_tls.c (-Dmalloc=h139_malloc ...) */
static long blocks;
void *h139_malloc(size_t n) { void *p = malloc(n); if (p) blocks++; return p; }
void *h139_calloc(size_t a, size_t b) { void *p = calloc(a, b); if (p) blocks++; return p; }
void h139_free(void *p) { if (p) { blocks--; free(p); } }

static int (*k_create)(pthread_key_t *, void (*)(void *));
static void *(*k_get)(pthread_key_t);
static int (*k_set)(pthread_key_t, const void *);
static int (*k_delete)(pthread_key_t);

/* --- the model of Rust std --- */
#define DEFER ((void *)1)
#define RUN ((void *)2)
#define DESTROYED ((void *)2)
static pthread_key_t K_CURRENT, K_ID0, K_ID32, K_CLEANUP, K_CTX, K_CTX2;
static long handle_live, handle_dropped, values_live, cleanup_calls;

typedef struct { int refs; char name[24]; } handle_t;
static void handle_unref(handle_t *h) { if (--h->refs == 0) { free(h); handle_live--; handle_dropped++; } }

static void cleanup_run(void *state);
static void guard_enable(void) { k_set(K_CLEANUP, DEFER); }
static void drop_current(void)
{
    void *cur = k_get(K_CURRENT);
    if ((uintptr_t)cur > (uintptr_t)DESTROYED) { k_set(K_CURRENT, DESTROYED); handle_unref(cur); }
}
static void cleanup_run(void *state)
{
    if (state == DEFER) k_set(K_CLEANUP, RUN);
    else { assert(state == RUN); cleanup_calls++; drop_current(); }
}
typedef struct { pthread_key_t key; char *payload; } value_t;
static void destroy_value(void *p)
{
    value_t *v = p;
    pthread_key_t key = v->key;
    k_set(key, (void *)1);
    free(v->payload); free(v); values_live--;
    k_set(key, NULL);
    guard_enable();
}
static void storage_get(pthread_key_t key)
{
    void *p = k_get(key);
    if ((uintptr_t)p > 1) return;
    value_t *v = malloc(sizeof *v);
    v->key = key; v->payload = malloc(200); values_live++;
    k_set(key, v);
}

static void make_keys(void)
{
    assert(k_create(&K_CLEANUP, cleanup_run) == 0);
    assert(k_create(&K_CURRENT, NULL) == 0);
    assert(k_create(&K_ID0, NULL) == 0);
    assert(k_create(&K_ID32, NULL) == 0);
    assert(k_create(&K_CTX, destroy_value) == 0);
    assert(k_create(&K_CTX2, destroy_value) == 0);
}

/* std::thread::Builder::spawn ... the thread's main ... pthread_exit, join */
static pthread_key_t KS[3];   /* #150: the current start's own keys */
static int per_start_keys;
static void run_thread(int task, unsigned id, int body)
{
    handle_t *h = malloc(sizeof *h);
    h->refs = 2; snprintf(h->name, sizeof h->name, "tokio-runtime-worker");
    handle_live++;
    int was = host139_cur;
    host139_cur = task;
    k_set(K_ID0, (void *)(uintptr_t)id); /* id::set */
    k_set(K_ID32, NULL);
    guard_enable();                      /* set_current */
    k_set(K_CURRENT, h);
    if (body) { storage_get(K_CTX); storage_get(K_CTX2); (void)k_get(K_CURRENT); }
    if (body && per_start_keys) { k_set(KS[0], h); k_set(KS[1], (void *)(uintptr_t)id); storage_get(KS[2]); }
    pthread_internal_local_storage_destructor_callback(NULL); /* pthread_exit */
    host139_tasks[task].tls = NULL; host139_tasks[task].cb = NULL;
    host139_cur = was;
    handle_unref(h); /* JoinHandle::join */
}

static int run(int wrap)
{
    k_create = wrap ? __wrap_pthread_key_create : __real_pthread_key_create;
    k_get = wrap ? __wrap_pthread_getspecific : __real_pthread_getspecific;
    k_set = wrap ? __wrap_pthread_setspecific : __real_pthread_setspecific;
    k_delete = wrap ? __wrap_pthread_key_delete : __real_pthread_key_delete;
    make_keys();
    int fail = 0;
    long b0 = blocks, live0 = handle_live, b1 = 0;
    int64_t s1[8] = {0};
    int stale = 0;
    for (int cycle = 1; cycle <= 20; cycle++) {
        if (per_start_keys) {
            /* the start makes its keys (on the app's thread, task 50) */
            host139_cur = 50;
            assert(k_create(&KS[0], NULL) == 0 && k_create(&KS[1], NULL) == 0 && k_create(&KS[2], destroy_value) == 0);
            k_set(KS[0], (void *)0x50);
            host139_cur = 51;
            if (k_get(KS[0]) != NULL) stale++;   /* the last start's value under this start's key number */
            k_set(KS[0], (void *)0x51);
            host139_cur = 0;
        }
        for (int t = 0; t < 9; t++) run_thread(1 + t, (unsigned)(cycle * 16 + t), t != 3);
        if (per_start_keys) {
            /* the stop: the app's thread deletes the start's keys */
            host139_cur = 50;
            for (int i = 2; i >= 0; i--) assert(k_delete(KS[i]) == 0);
            host139_cur = 0;
        }
        long left = handle_live - live0;
        long db = blocks - b0;
        if (per_start_keys) {
            int64_t s[8];
            assert(sgtor_tls_stats(s, 8) == 8);
            if (cycle == 1) { b1 = db; memcpy(s1, s, sizeof s); }
            else if (db != b1 || s[0] != s1[0] || s[1] != s1[1] || s[5] != 0) {
                fail = 1;
                printf("  keys cycle %2d: blocks %+ld (cycle 1: %+ld), keys %lld (%lld), tables live %lld (%lld), spill %lld\n", cycle, db, b1,
                       (long long)s[0], (long long)s1[0], (long long)s[1], (long long)s1[1], (long long)s[5]);
            }
            if (cycle <= 2 || cycle == 20)
                printf("  keys cycle %2d: handles left %ld, blocks %+ld (cycle 1: %+ld), keys %lld, tables live %lld, made %lld, freed %lld, spill %lld, values live %ld\n",
                       cycle, left, db, b1, (long long)s[0], (long long)s[1], (long long)s[2], (long long)s[3], (long long)s[5], values_live);
            if (left != 0 || values_live != 0) fail = 1;
            continue;
        }
        if (cycle <= 2 || cycle == 20)
            printf("  %s cycle %2d: handles left %ld (%ld per cycle), ESP-IDF/sg blocks %+ld, values live %ld, cleanup RUN calls %ld\n",
                   wrap ? "wrap" : "idf ", cycle, left, left / cycle, db, values_live, cleanup_calls);
        if (wrap && (left != 0 || db != 0 || values_live != 0)) fail = 1;
        if (!wrap && left != 9L * cycle) fail = 1; /* the leak reproduced */
    }
    if (per_start_keys) {
        printf("  keys: a persistent thread that did not delete the key saw the last start's value under the new key in %d of 19 cycles\n", stale);
        printf("test_tls_139 keys (#150, 20 cycles, keys per start): %s\n", fail ? "FAIL" : "PASS");
        return fail;
    }
    if (wrap) {
        int64_t s[8];
        assert(sgtor_tls_stats(s, 8) == 8);
        printf("  wrap tls stats: keys %lld, tables live %lld, made %lld, freed %lld, foreign %lld, spill %lld, turns max %lld, late %lld\n",
               (long long)s[0], (long long)s[1], (long long)s[2], (long long)s[3], (long long)s[4], (long long)s[5],
               (long long)s[6], (long long)s[7]);
        if (s[1] != 0 || s[2] != 180 || s[5] != 0) fail = 1;
        /* A FreeRTOS task (no pthread): FreeRTOS deletes it and the idle task (slot 0) runs the callback. */
        host139_cur = 40;
        k_set(K_CURRENT, (void *)0x1000);
        host139_cur = 0;
        long bb = blocks;
        host139_tasks[40].cb(0, host139_tasks[40].tls);
        host139_tasks[40].tls = NULL;
        assert(sgtor_tls_stats(s, 8) == 8);
        printf("  wrap FreeRTOS task end in the idle task: tables live %lld, foreign freed %lld, idle task TLS %s, blocks %+ld\n",
               (long long)s[1], (long long)s[4], host139_tasks[0].tls ? "SET (wrong)" : "none", blocks - bb);
        if (s[1] != 0 || s[4] != 1 || host139_tasks[0].tls != NULL) fail = 1;
    }
    printf("%s: %s\n", wrap ? "test_tls_139 wrap" : "test_tls_139 idf (leak reproduced?)", fail ? "FAIL" : "PASS");
    return fail;
}

int main(int argc, char **argv)
{
    per_start_keys = argc > 1 && strcmp(argv[1], "keys") == 0;
    int wrap = per_start_keys || (argc > 1 && strcmp(argv[1], "wrap") == 0);
    return run(wrap);
}
