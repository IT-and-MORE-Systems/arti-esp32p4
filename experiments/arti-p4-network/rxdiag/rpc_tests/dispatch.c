/* Run the production RX router directly on decoded test responses. The harness
 * owns RX scheduling and uses the real TX worker. */
#define eh_rpc_rx_init unused_rx_init
#define eh_rpc_rx_start unused_rx_start
#define eh_rpc_rx_stop unused_rx_stop
#define eh_rpc_rx_deinit unused_rx_deinit
#include "eh_host_feat_rpc_rx.c"

void dispatch_response(uint32_t uid, void *cmd)
{
    eh_host_rpc_rx_msg_t message = {
        .kind = EH_RPC_RX_REQUEST_RESPONSE, .uid = uid, .ctrl_cmd = cmd
    };
    route_rx(&message);
}
