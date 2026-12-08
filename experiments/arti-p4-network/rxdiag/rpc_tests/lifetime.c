/* Deterministic host port for the corrected transaction sources. No hardware I/O. */
#ifndef _WIN32
#define _XOPEN_SOURCE 700
#endif
#include <assert.h>
#include <inttypes.h>
#include <stdio.h>
#include <string.h>
#include "eh_host_feat_rpc_priv.h"
#include "core_port.h"
#include <errno.h>
#undef free
#ifdef _WIN32
#include <windows.h>
#else
#include <ucontext.h>
#endif

enum { CAPACITY=3, MAX_CALLS=96 };
/* POST_RACE suspends the responder after it releases the waiter's lock and
 * lets that waiter reach its deadline. DOUBLE_REPLY sends two replies.
 * REPLY_ONCE sends one reply whenever the worker transmits. */
enum schedule { HOLD_QUEUE, HOLD_SERIALIZER, RESTART_DURING_BORROW, EARLY_RESPONSE, COMPLETE, COMPLETE_AT_DEADLINE, PACK_FAIL,
                POST_RACE, DOUBLE_REPLY, REPLY_ONCE };

/* Ownership invariants. The regression build aborts on the first violation.
 * The contrast build (RPC_CONTRAST) counts it and refuses only the invalid
 * seam operation. Seam objects live in static arenas, so no released storage
 * is reused and every check reads metadata before any access. */
enum violation { V_RELEASE_QUEUED, V_RELEASE_SERIALIZING, V_DOUBLE_RELEASE, V_ACCESS_RELEASED,
                 V_SIGNAL_RETIRED, V_SIGNAL_UNLOCKED, V_DESTROY_RETIRED, V_KINDS };
static unsigned violations[V_KINDS];
#ifdef RPC_CONTRAST
#define VIOLATION(kind) ((void)violations[kind]++)
#else
#define VIOLATION(kind) do { violations[kind]++; assert(!#kind); } while (0)
#endif
static enum schedule plan;
static uint64_t host_ms;
static unsigned req_count, req_freed, resp_count, resp_freed, last_uid;
static unsigned sem_count, sem_freed, max_queue, max_retained;
static unsigned wait_calls;
static uint8_t wires[MAX_CALLS][sizeof(uint32_t)];
static bool wire_live[MAX_CALLS];
static unsigned n_wire, wire_freed;
void rpc_test_free(void *ptr) {
    for (unsigned i=0;i<n_wire;i++) {
        if (ptr==wires[i]) {
            assert(wire_live[i]);
            wire_live[i]=false;
            wire_freed++;
            return;
        }
    }
    free(ptr);
}
static bool in_worker, hold_exit;
static void run_worker(void);
static void yield_worker(void);
static unsigned engine_sems;
static uint32_t retired_uid;
static bool post(uint32_t uid);
extern void dispatch_response(uint32_t uid, void *cmd);
struct envelope {
    eh_rpc_ctrl_cmd_prefix_t header;
    bool request, live, queued, serializing;
    bool released; /* Contrast only: the owner released it while referenced. */
};
static struct envelope objects[MAX_CALLS];
static unsigned n_objects;
static struct envelope *submitting;

static struct envelope *allocate(bool request) {
    assert(n_objects < MAX_CALLS);
    struct envelope *e = &objects[n_objects++];
    e->live = true;
    e->request = request;
    if (request) req_count++; else resp_count++;
    return e;
}
static struct envelope *lookup(void *p) {
    for (unsigned i=0; i<n_objects; i++)
        if (p == &objects[i]) return &objects[i];
    abort();
}
static bool releasable(const struct envelope *e) {
    return e->live && !e->queued && !e->serializing;
}
static void release(void *p) {
    if (!p) return;
    struct envelope *e = lookup(p);
    if (!e->live || e->released) {
        VIOLATION(V_DOUBLE_RELEASE);
        return;
    }
    if (e->queued || e->serializing) {
        VIOLATION(e->queued ? V_RELEASE_QUEUED : V_RELEASE_SERIALIZING);
        e->released = true; /* Keep metadata; later access is detectable. */
    } else {
        e->live = false;
    }
    if (e->request) req_freed++; else resp_freed++;
}

/* Keep object metadata in bounded arenas. Invalid operations are rejected
 * before dereferencing any simulated retired handle. */
struct mutex { bool live, held; };
struct semaphore { bool live, signaled; struct mutex *owner; };
static struct mutex mutexes[16], *last_unlock;
static unsigned n_mutex;
static struct semaphore sems[MAX_CALLS];
eh_host_port_mutex_t *eh_host_port_mutex_create(void) {
    assert(n_mutex<16);
    mutexes[n_mutex].live=true;
    return &mutexes[n_mutex++];
}
int eh_host_port_mutex_lock(struct mutex *m) {
    assert(m && m->live && !m->held);
    m->held=true;
    return 0;
}
static struct mutex *waiting_lock, *race_lock;
int eh_host_port_mutex_unlock(struct mutex *m) {
    assert(m && m->live && m->held);
    m->held=false;
    last_unlock=m;
    if (in_worker && race_lock && m==race_lock) {
        race_lock=NULL;
        yield_worker(); /* The waiter's deadline expires here. */
    }
    if (!in_worker && plan==EARLY_RESPONSE && submitting && submitting->queued) {
        submitting=NULL;
        run_worker(); /* After enqueue unlocked, before the caller enters wait. */
    }
    return 0;
}
void eh_host_port_mutex_destroy(struct mutex *m) {
    assert(m && m->live && !m->held);
    m->live=false;
}
struct semaphore *eh_host_port_sem_create(void) {
    assert(sem_count<MAX_CALLS);
    sems[sem_count].live=true;
    return &sems[sem_count++];
}
static bool signal_permitted(const struct semaphore *s) {
    return s->live && (!s->owner || s->owner->held);
}
int eh_host_port_sem_post(struct semaphore *s) {
    assert(s);
    if (!s->live) {
        VIOLATION(V_SIGNAL_RETIRED);
        return -1;
    }
    if (!signal_permitted(s)) VIOLATION(V_SIGNAL_UNLOCKED);
    s->signaled=true;
    return 0;
}
void eh_host_port_sem_destroy(struct semaphore *s) {
    if (!s) return;
    if (!s->live) {
        VIOLATION(V_DESTROY_RETIRED);
        return;
    }
    s->live=false;
    sem_freed++;
}

struct task {
    eh_host_port_task_create_cfg_t cfg;
    bool done;
#ifdef _WIN32
    void *worker, *caller;
#else
    ucontext_t worker, caller;
    char stack[65536];
#endif
};
static struct task tx_task;
static void yield_worker(void) {
    in_worker=false;
#ifdef _WIN32
    SwitchToFiber(tx_task.caller);
#else
    assert(swapcontext(&tx_task.worker,&tx_task.caller)==0);
#endif
    in_worker=true;
}
static void run_worker(void) {
    assert(!in_worker && !tx_task.done);
    in_worker=true;
#ifdef _WIN32
    SwitchToFiber(tx_task.worker);
#else
    assert(swapcontext(&tx_task.caller,&tx_task.worker)==0);
#endif
    in_worker=false;
}
#ifdef _WIN32
static VOID WINAPI start_worker(LPVOID ignored) {
    (void)ignored;
#else
static void start_worker(void) {
#endif
    tx_task.cfg.fn(tx_task.cfg.arg);
    tx_task.done=true;
    yield_worker();
    abort();
}
int eh_host_port_task_create(const eh_host_port_task_create_cfg_t *cfg, struct task **out) {
    assert(!strcmp(cfg->name,"eh_rpc_tx"));
    tx_task.cfg=*cfg;
    tx_task.done=false;
#ifdef _WIN32
    tx_task.caller=IsThreadAFiber()?GetCurrentFiber():ConvertThreadToFiber(NULL);
    tx_task.worker=CreateFiber(65536,start_worker,NULL);
    assert(tx_task.caller && tx_task.worker);
#else
    assert(getcontext(&tx_task.worker)==0);
    tx_task.worker.uc_stack.ss_sp=tx_task.stack;
    tx_task.worker.uc_stack.ss_size=sizeof(tx_task.stack);
    tx_task.worker.uc_link=NULL;
    makecontext(&tx_task.worker,start_worker,0);
#endif
    *out=&tx_task;
    return 0;
}
void eh_host_port_task_join(struct task *task) {
    assert(task==&tx_task);
    if (!task->done) run_worker();
    assert(task->done);
}
void eh_host_port_task_destroy(struct task *task) {
    assert(task->done);
#ifdef _WIN32
    DeleteFiber(task->worker);
#endif
}
void eh_host_port_task_delay_ms(uint32_t ms) {
    if (in_worker) yield_worker();
    else host_ms+=ms;
}
int64_t esp_timer_get_time(void) { return (int64_t)host_ms*1000; }

struct item { unsigned char *data; struct envelope *lease; bool wake; };
struct queue {
    struct item *items;
    unsigned count, cap;
    size_t width;
};
static struct queue *txq;
struct queue *eh_host_port_queue_create(size_t cap, size_t width) {
    struct queue *q=calloc(1,sizeof(*q));
    assert(q && (cap==CAPACITY || cap==EH_RPC_DEFAULT_QUEUE_DEPTH));
    q->width=width;
    q->cap=cap;
    q->items=calloc(cap,sizeof(*q->items));
    assert(q->items);
    txq=q;
    return q;
}
int eh_host_port_queue_send(struct queue *q,const void *item,uint32_t timeout) {
    assert(q==txq && timeout==0);
    if (q->count==q->cap) return -1;
    struct item *i=&q->items[q->count++];
    i->data=malloc(q->width);
    assert(i->data);
    memcpy(i->data,item,q->width);
    i->lease=submitting;
    i->wake=!submitting && !eh_rpc_is_ready();
    if (submitting) {
        assert(releasable(submitting));
        submitting->queued=true;
        unsigned active=req_count-req_freed;
        if (active>max_retained) max_retained=active;
        if (q->count>max_queue) max_queue=q->count;
    }
    return 0;
}
int eh_host_port_queue_receive(struct queue *q,void *item,uint32_t timeout) {
    while (!q->count) {
        if (!timeout) return -1;
        assert(in_worker);
        yield_worker();
    }
    struct item first=q->items[0];
    if (first.lease) {
        assert(first.lease->live && first.lease->queued);
        first.lease->queued=false;
    }
    memcpy(item,first.data,q->width);
    free(first.data);
    memmove(q->items,q->items+1,(--q->count)*sizeof(*q->items));
    return 0;
}
void eh_host_port_queue_destroy(struct queue *q) {
    assert(q==txq);
    /* A worker stopped before its first receive can leave the wake marker. */
    for (unsigned i=0;i<q->count;i++) {
        assert(q->items[i].wake && !q->items[i].lease);
        free(q->items[i].data);
    }
    free(q->items);
    free(q);
    txq=NULL;
}
int eh_host_port_sem_wait_ms(struct semaphore *s,uint32_t timeout) {
    assert(!in_worker && s && s->live);
    if (timeout==EH_RPC_TEARDOWN_TIMEOUT_MS) {
        if (hold_exit) { host_ms+=timeout; return -1; }
        if (!s->signaled) run_worker();
        assert(s->signaled);
        return 0;
    }
    assert(timeout==17);
    wait_calls++;
    s->owner=last_unlock;
    waiting_lock=s->owner;
    submitting=NULL;
    if (retired_uid) {
        assert(!post(retired_uid));
        retired_uid=0;
    }
    if (!s->signaled && plan!=HOLD_QUEUE) run_worker();
    if (s->signaled && plan!=COMPLETE_AT_DEADLINE && plan!=POST_RACE) return 0;
    host_ms+=timeout;
    return -1;
}
static int pack(const eh_host_rpc_tx_ctx_t *args,uint8_t **out,size_t *len) {
    struct envelope *req=lookup(args->app_req);
    assert(releasable(req) && req->request);
    bool touched_released=req->released;
    req->serializing=true;
    last_uid=args->uid;
    if (!in_worker && plan==RESTART_DURING_BORROW) {
        assert(eh_host_feat_rpc_stop()==0);
        assert(eh_host_feat_rpc_start()==0);
    }
    if (in_worker && plan==HOLD_SERIALIZER) yield_worker();
    assert(req->live && req->serializing);
    touched_released|=req->released; /* The serializer reads it after the yield. */
    if (touched_released) VIOLATION(V_ACCESS_RELEASED);
    req->serializing=false;
    if (plan==PACK_FAIL) return -1;
    *len=sizeof(args->uid);
    assert(n_wire<MAX_CALLS);
    wire_live[n_wire]=true;
    *out=wires[n_wire++];
    memcpy(*out,&args->uid,*len);
    return 0;
}
static bool post(uint32_t uid) {
    struct envelope *resp=allocate(false);
    dispatch_response(uid,resp);
    return resp->live;
}
static int send_bytes(const uint8_t *buf,size_t len,void *unused) {
    uint32_t uid;
    (void)unused;
    assert(len==sizeof(uid));
    memcpy(&uid,buf,len);
    if (plan==EARLY_RESPONSE || plan==COMPLETE || plan==COMPLETE_AT_DEADLINE) {
        assert(post(uid));
        assert(!post(uid)); /* A second completion cannot replace the first. */
    } else if (plan==POST_RACE) {
        race_lock=waiting_lock;
        (void)post(uid);
        race_lock=NULL;
    } else if (plan==DOUBLE_REPLY) {
        (void)post(uid);
        (void)post(uid);
    } else if (plan==REPLY_ONCE) {
        (void)post(uid);
    }
    return 0;
}
static int decode(const uint8_t *buf,size_t len,eh_host_rpc_rx_msg_t *out) { abort(); }
static int register_rx(int (*cb)(const uint8_t*,size_t,void*),void *ctx,void *io) { return 0; }
static int lifecycle(void *ignored) { return 0; }
int eh_rpc_evt_init(const eh_host_id_ranges_t *r) { return 0; }
void eh_rpc_evt_deinit(void) {}
int eh_rpc_evt_dispatch(int32_t id,const void *cmd) { abort(); }
int eh_rpc_rx_init(uint32_t depth) { return 0; }
void eh_rpc_rx_deinit(void) {}
int eh_rpc_rx_start(void) { return 0; }
int eh_rpc_rx_stop(void) { return 0; }
static esp_timer_create_args_t armed_timer;
static bool timer_live;
int esp_timer_create(const esp_timer_create_args_t *args,esp_timer_handle_t *out) {
    assert(!timer_live);
    armed_timer=*args;
    *out=&armed_timer;
    timer_live=true;
    return 0;
}
int esp_timer_start_once(esp_timer_handle_t h,uint64_t us) {
    assert(h==&armed_timer && timer_live && us==17000);
    return 0;
}
int esp_timer_stop(esp_timer_handle_t h) { assert(h==&armed_timer && timer_live); return 0; }
int esp_timer_delete(esp_timer_handle_t h) { assert(h==&armed_timer && timer_live); timer_live=false; return 0; }
#ifndef RPC_CONTRAST /* Regression-only scenarios follow. */
static unsigned async_timeouts, async_cancels;
static void async_cb(void *response,void *arg,int status) {
    assert(!response);
    if (status==EH_RPC_STATUS_TIMEOUT) async_timeouts++;
    else { assert(status==EH_RPC_STATUS_TRANSPORT); async_cancels++; }
}
static void call(enum schedule schedule,int expected,unsigned elapsed);
static void shared_paths(void) {
    /* Borrowed raw requests and fire-and-forget leave the caller its input. */
    plan=HOLD_QUEUE;
    struct envelope *borrowed=allocate(true);
    void *out=NULL;
    assert(eh_host_feat_rpc_request(21,borrowed,17,&out)!=0 && !out);
    release(borrowed);
    struct envelope *unclaimed=allocate(true);
    /* Drain the timed-out borrowed item first, without a response. */
    plan=HOLD_QUEUE;
    run_worker();
    plan=COMPLETE;
    assert(eh_host_feat_rpc_request(21,unclaimed,17,NULL)==0);
    release(unclaimed);
    plan=HOLD_QUEUE;
    struct envelope *sent=allocate(true);
    assert(eh_host_feat_rpc_send(21,sent)==0);
    release(sent);
    run_worker();
    struct envelope *stale=allocate(true);
    plan=RESTART_DURING_BORROW;
    assert(eh_host_feat_rpc_request(21,stale,17,&out)!=0 && !out);
    assert(stale->live && txq->count==0);
    release(stale);
    /* The timed-out async callback does not own the active serializer's request. */
    struct envelope *async=allocate(true);
    async->header.rpc_rsp_cb=async_cb;
    plan=HOLD_SERIALIZER;
    submitting=async;
    assert(eh_host_feat_rpc_request(21,async,17,&out)==0);
    submitting=NULL;
    run_worker();
    assert(async->serializing && timer_live);
    armed_timer.callback(armed_timer.arg);
    assert(!timer_live && async->live && async_timeouts==1);
    plan=HOLD_QUEUE;
    run_worker();
    assert(!post(last_uid) && !async->live);
    for (unsigned i=0;i<CAPACITY;i++) call(HOLD_QUEUE,-1,17);
    struct envelope *refused=allocate(true);
    refused->header.rpc_rsp_cb=async_cb;
    submitting=refused;
    assert(eh_host_feat_rpc_request(21,refused,17,&out)!=0);
    submitting=NULL;
    assert(!refused->live && !timer_live && async_timeouts==1 && async_cancels==0);
    run_worker();
    struct envelope *pending=allocate(true);
    pending->header.rpc_rsp_cb=async_cb;
    submitting=pending;
    assert(eh_host_feat_rpc_request(21,pending,17,&out)==0);
    submitting=NULL;
    assert(timer_live && pending->queued && async_cancels==0);
    assert(eh_host_feat_rpc_stop()==0);
    engine_sems=0;
    assert(!timer_live && !pending->live && async_timeouts==1 && async_cancels==1);
    assert(eh_host_feat_rpc_start()==0);
    struct envelope *awaiting=allocate(true);
    awaiting->header.rpc_rsp_cb=async_cb;
    submitting=awaiting;
    assert(eh_host_feat_rpc_request(21,awaiting,17,&out)==0);
    submitting=NULL;
    run_worker();
    assert(!awaiting->live && timer_live);
    assert(eh_host_feat_rpc_stop()==0);
    assert(!timer_live && async_timeouts==1 && async_cancels==2);
}
static void call(enum schedule schedule,int expected,unsigned elapsed) {
    plan=schedule;
    struct envelope *req=allocate(true);
    submitting=req;
    void *out=NULL;
    uint64_t start=host_ms;
    int rc=eh_host_feat_rpc_request_sync(21,req,&out);
    submitting=NULL;
    assert(rc==expected && host_ms-start==elapsed);
    assert((out!=NULL)==(rc==0));
    if (out) release(out);
}
static void balanced(void) {
    assert(req_count==req_freed && resp_count==resp_freed && sem_count==sem_freed+engine_sems && n_wire==wire_freed);
}
#endif
static const eh_host_rpc_io_ops_t *core_io;
static const eh_host_rpc_proto_ops_t *core_proto;
static unsigned core_down_count, reentries;
int eh_host_port_mutex_lock_wait_ms(struct mutex *m,uint32_t timeout) {
    assert(m && m->live && !m->held); /* A reentrant wait is an invariant failure. */
    return eh_host_port_mutex_lock(m);
}
int eh_host_mcu_vserial_init(const eh_host_mcu_vserial_cfg_t *cfg) { return 0; }
int eh_host_mcu_vserial_deinit(void) { core_down_count++; return 0; }
const eh_host_rpc_io_ops_t *eh_host_mcu_vserial_get_ops(void) { return core_io; }
const eh_host_rpc_proto_ops_t *eh_host_feat_rpc_ext_v2_proto_ops(void) { return core_proto; }
eh_host_id_ranges_t eh_host_feat_rpc_ext_v2_id_ranges(void) { return (eh_host_id_ranges_t){0}; }
bool eh_host_transport_is_config_valid(void) { return true; }
int eh_host_transport_set_default_config(void) { return 0; }
void eh_host_transport_config_set_in_use(bool used) {}
void eh_host_feat_system_init(void) {}
void eh_host_feat_system_deinit(void) {}
void eh_host_auto_deinit_features(void) {}
int eh_host_auto_init_wait(uint32_t timeout) { return 0; }
int eh_host_core_bringup(void) { return 0; }
int esp_event_loop_create_default(void) { return 0; }
int esp_event_post(int base,int32_t id,void *data,size_t size,uint32_t timeout) { return 0; }
#ifndef RPC_CONTRAST /* Requires the corrected core lifecycle. */
static void reenter_core(void *response,void *unused,int status) {
    assert(!response && status==EH_RPC_STATUS_TRANSPORT);
    uint64_t before=host_ms;
    assert(eh_host_init(NULL)==-EBUSY);
    assert(eh_host_deinit()==-EBUSY);
    assert(before==host_ms);
    reentries++;
}
static void outer_lifecycle(const eh_host_rpc_io_ops_t *io,const eh_host_rpc_proto_ops_t *ops) {
    core_io=io;
    core_proto=ops;
    assert(eh_host_init(NULL)==0);
    plan=HOLD_QUEUE;
    struct envelope *pending=allocate(true);
    pending->header.rpc_rsp_cb=reenter_core;
    submitting=pending;
    assert(eh_host_feat_rpc_request(21,pending,17,NULL)==0);
    submitting=NULL;
    assert(timer_live && pending->queued && reentries==0);
    assert(eh_host_deinit()==0);
    assert(!pending->live && !timer_live && reentries==1 && core_down_count==1);
    balanced();
}
int main(void) {
    /* Pure negative controls check the preconditions for release and post
     * against constructed handle metadata. No invalid operation is executed. */
    struct envelope synthetic={.live=true,.queued=true};
    assert(!releasable(&synthetic));
    synthetic.queued=false; synthetic.serializing=true;
    assert(!releasable(&synthetic));
    struct mutex lock={.live=true};
    struct semaphore handle={.live=true,.owner=&lock};
    assert(!signal_permitted(&handle));
    lock.held=true; handle.live=false;
    assert(!signal_permitted(&handle));

    eh_host_rpc_proto_ops_t ops={.pack_req_payload=pack,.free_ctrl_cmd=release,.decode_frame=decode};
    eh_host_rpc_io_ops_t io={.tx_bytes=send_bytes,.register_rx_cb=register_rx,.start=lifecycle,.stop=lifecycle};
    eh_host_feat_rpc_cfg_t config={.io_ops=&io,.proto_ops=&ops,.rpc_timeout_ms=17,.tx_queue_depth=CAPACITY};
    assert(eh_host_feat_rpc_init(&config)==0);
    assert(eh_host_feat_rpc_start()==0);
    engine_sems=sem_count-sem_freed;
    call(HOLD_QUEUE,-1,17);
    assert(req_count-req_freed==1 && txq->count==1);
    run_worker();
    balanced();
    assert(!post(last_uid));
    retired_uid=last_uid; /* Next registered caller reuses the table slot. */
    call(COMPLETE_AT_DEADLINE,0,17);
    call(EARLY_RESPONSE,0,0);
    balanced();
    call(PACK_FAIL,-1,0);
    balanced();
    call(HOLD_SERIALIZER,-1,17);
    assert(req_count-req_freed==1 && !txq->count);
    for (int i=0;i<CAPACITY;i++) call(HOLD_QUEUE,-1,17);
    assert(req_count-req_freed==CAPACITY+1 && txq->count==CAPACITY);
    call(HOLD_QUEUE,-1,0); /* Full queue: no response wait. */
    assert(max_queue==CAPACITY && max_retained==CAPACITY+1);
    hold_exit=true;
    uint64_t before=host_ms;
    assert(eh_host_feat_rpc_stop()!=0);
    assert(host_ms-before==EH_RPC_TEARDOWN_TIMEOUT_MS && req_count-req_freed==1);
    hold_exit=false;
    assert(eh_host_feat_rpc_stop()==0);
    engine_sems=0;
    balanced();
    assert(eh_host_feat_rpc_start()==0);
    engine_sems=sem_count-sem_freed;
    /* 17 sequential calls, each retiring its slot before the next one, so a
       freed slot is reused. This does not fill the 16-slot table. */
    for (unsigned i=0;i<EH_RPC_MAX_SYNC_TXN+1;i++) call(COMPLETE,0,0);
    balanced();
    shared_paths();
    balanced();
    assert(eh_host_feat_rpc_deinit()==0);
    engine_sems=0;
    balanced();
    outer_lifecycle(&io,&ops);
    printf("requests %u/%u, responses %u/%u, semaphores %u/%u, waits %u, "
           "deadline 17 virtual ms, peak admitted %u (%u queued)\n",
           req_freed,req_count,resp_freed,resp_count,sem_freed,sem_count,wait_calls,max_retained,max_queue);
    printf("serialized buffers %u/%u released\n",wire_freed,n_wire);
    return 0;
}
#endif
