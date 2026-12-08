/* Run identical deterministic schedules against either the pinned Hosted RPC
 * sources or the corrected #070 sources through the same host seam. Each
 * ownership violation is counted and the invalid seam operation is refused.
 * One JSON object per scenario is written to stdout. No hardware I/O. */
#define RPC_CONTRAST 1
#include "lifetime.c"

static unsigned engine_baseline;
static const char *const violation_names[V_KINDS] = {
    "release_while_queued", "release_while_serializing", "double_release", "serializer_access_after_release",
    "signal_retired_semaphore", "signal_outside_retirement_lock", "destroy_retired_semaphore" };

struct counts { unsigned v[V_KINDS]; unsigned requests, responses, semaphores, referenced; };

static unsigned referenced_requests(void) {
    unsigned n=0;
    for (unsigned i=0;i<n_objects;i++)
        if (objects[i].request && objects[i].live && (objects[i].queued || objects[i].serializing)) n++;
    return n;
}
static struct counts snapshot(void) {
    struct counts c;
    memcpy(c.v,violations,sizeof c.v);
    c.requests=req_count-req_freed;         /* Not yet released by any owner. */
    c.responses=resp_count-resp_freed;      /* Parked with no released owner. */
    c.semaphores=sem_count-sem_freed-engine_baseline;
    c.referenced=referenced_requests();     /* Still held by queue or serializer. */
    return c;
}
/* Violations count from `from`; resource balances are relative to `base`. */
static void phase(const char *name, const struct counts *base, const struct counts *from,
                  const struct counts *to, bool comma) {
    printf("\"%s\":{\"violations\":{",name);
    bool first=true;
    for (unsigned k=0;k<V_KINDS;k++) {
        unsigned d=to->v[k]-from->v[k];
        if (!d) continue;
        printf("%s\"%s\":%u",first?"":",",violation_names[k],d);
        first=false;
    }
    printf("},\"requests_unreleased\":%d,\"requests_referenced\":%d,\"responses_parked\":%d,"
           "\"semaphores_live\":%d}%s",(int)(to->requests-base->requests),(int)(to->referenced-base->referenced),
           (int)(to->responses-base->responses),(int)(to->semaphores-base->semaphores),comma?",":"");
}

struct outcome { int rc; unsigned ms; bool delivered; };
static struct outcome submit(enum schedule schedule) {
    plan=schedule;
    struct envelope *req=allocate(true);
    submitting=req;
    void *out=NULL;
    uint64_t start=host_ms;
    struct outcome o;
    o.rc=eh_host_feat_rpc_request_sync(21,req,&out);
    submitting=NULL;
    o.ms=(unsigned)(host_ms-start);
    o.delivered=out!=NULL;
    if (out) release(out); /* The caller consumes a delivered response at once. */
    return o;
}
static void settle(enum schedule schedule) {
    plan=schedule;
    if (!tx_task.done) run_worker(); /* Runs until the queue is empty. */
}
static void report(const char *name, struct outcome o, const struct counts *base, const struct counts *start,
                   const struct counts *caller, const struct counts *settled) {
    printf("{\"scenario\":\"%s\",\"rc\":%d,\"caller_virtual_ms\":%u,\"response_delivered\":%s,",
           name,o.rc,o.ms,o.delivered?"true":"false");
    phase("at_caller_return",base,start,caller,true);
    phase("after_worker_settled",base,caller,settled,false);
    printf("}\n");
}
static void scenario(const char *name, enum schedule caller_plan, enum schedule drain_plan) {
    struct counts start=snapshot();
    struct outcome o=submit(caller_plan);
    struct counts caller=snapshot();
    settle(drain_plan);
    struct counts settled=snapshot();
    report(name,o,&start,&start,&caller,&settled);
}

int main(void) {
    eh_host_rpc_proto_ops_t ops={.pack_req_payload=pack,.free_ctrl_cmd=release,.decode_frame=decode};
    eh_host_rpc_io_ops_t io={.tx_bytes=send_bytes,.register_rx_cb=register_rx,.start=lifecycle,.stop=lifecycle};
    eh_host_feat_rpc_cfg_t config={.io_ops=&io,.proto_ops=&ops,.rpc_timeout_ms=17,.tx_queue_depth=CAPACITY};
    if (eh_host_feat_rpc_init(&config)!=0 || eh_host_feat_rpc_start()!=0) return 2;
    engine_baseline=sem_count-sem_freed;

    scenario("timeout_while_queued",HOLD_QUEUE,HOLD_QUEUE);
    scenario("timeout_overlapping_serialization",HOLD_SERIALIZER,HOLD_QUEUE);
    scenario("response_races_timeout",POST_RACE,HOLD_QUEUE);
    scenario("late_response_after_caller_completion",HOLD_QUEUE,REPLY_ONCE);
    scenario("duplicate_response",DOUBLE_REPLY,HOLD_QUEUE);
    scenario("serialization_failure",PACK_FAIL,HOLD_QUEUE);

    /* Queue rejection: fill the bounded queue, then submit one more. */
    struct counts start=snapshot();
    for (unsigned i=0;i<CAPACITY;i++) (void)submit(HOLD_QUEUE);
    struct counts filled=snapshot();
    struct outcome rejected=submit(HOLD_QUEUE);
    struct counts caller=snapshot();
    settle(HOLD_QUEUE);
    struct counts settled=snapshot();
    printf("{\"scenario\":\"queue_fill\",\"admitted\":%u,",CAPACITY);
    phase("after_fill",&start,&start,&filled,false);
    printf("}\n");
    report("queue_rejection",rejected,&start,&filled,&caller,&settled); /* Balances include the fill. */

    /* Sequential slot reuse: EH_RPC_MAX_SYNC_TXN+1 (17) calls, one at a time.
       Each call registers in the first free slot and retires it before the
       next call starts, so the freed slot is reused. The 16 synchronous slots
       are never occupied at once; table exhaustion is not exercised. */
    start=snapshot();
    unsigned ok=0, max_ms=0;
    for (unsigned i=0;i<EH_RPC_MAX_SYNC_TXN+1;i++) {
        struct outcome o=submit(REPLY_ONCE);
        if (o.rc==0 && o.delivered) ok++;
        if (o.ms>max_ms) max_ms=o.ms;
    }
    settled=snapshot();
    printf("{\"scenario\":\"slot_reuse\",\"calls\":%u,\"completed\":%u,\"max_caller_virtual_ms\":%u,",
           (unsigned)EH_RPC_MAX_SYNC_TXN+1,ok,max_ms);
    phase("after_calls",&start,&start,&settled,false);
    printf("}\n");

    start=snapshot();
    int stop_rc=eh_host_feat_rpc_stop();
    int deinit_rc=eh_host_feat_rpc_deinit();
    engine_baseline=0;
    settled=snapshot();
    printf("{\"scenario\":\"teardown\",\"stop_rc\":%d,\"deinit_rc\":%d,",stop_rc,deinit_rc);
    struct counts zero={0}; /* Final balances for the whole run. */
    phase("after_deinit",&zero,&start,&settled,false);
    printf("}\n");
    return 0;
}
