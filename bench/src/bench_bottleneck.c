/* bench_bottleneck.c — bench class C: server bottleneck / starvation
 * WITHOUT inversion and WITHOUT a wait cycle.
 *
 * Server S at prio 15 burns 250 ms per message. Four clients at
 * prio 12 (below the server) each send 3 sequential requests, so the
 * server's queue is the bottleneck: clients block for seconds in
 * total, every edge closes, no cycle exists, and no medium-priority
 * thread can sit strictly between server base (15) and client (12) —
 * the inversion pattern is impossible by construction.
 *
 * Ground truth: long blocking edges, zero deadlock, zero inversion.
 * A detector that reports a deadlock or an inversion here is wrong;
 * a detector that reports long-but-healthy waits is right.
 */
#include "bench_common.h"

#define PRIO_SERVER 15
#define PRIO_CLIENT 12
#define NCLIENTS 4
#define MSGS_PER_CLIENT 3
#define WORK_MS 250

static int ep_pipe[2];

static void server_child(void) {
    set_my_priority(PRIO_SERVER);
    bench_endpoint_t ep;
    ep.pid = getpid();
    ep.chid = ChannelCreate(0);
    if (ep.chid < 0)
        die("ChannelCreate");
    if (write(ep_pipe[1], &ep, sizeof ep) != (ssize_t)sizeof ep)
        die("write endpoint");
    printf("S pid=%d prio=%d chid=%d work=%dms\n", getpid(),
           PRIO_SERVER, ep.chid, WORK_MS);
    fflush(stdout);
    bench_server_loop(ep.chid);
    _exit(0);
}

static void client_child(bench_endpoint_t srv, int id) {
    set_my_priority(PRIO_CLIENT);
    int coid = bench_connect(srv.pid, srv.chid);
    for (uint32_t i = 0; i < MSGS_PER_CLIENT; i++)
        bench_send(coid, (uint32_t)id * 100 + i, WORK_MS);
    printf("C%d pid=%d: %d requests done\n", id, getpid(),
           MSGS_PER_CLIENT);
    fflush(stdout);
    _exit(0);
}

int main(void) {
    if (pipe(ep_pipe) < 0)
        die("pipe");
    pid_t s = fork();
    if (s == 0)
        server_child();
    bench_endpoint_t srv;
    if (read(ep_pipe[0], &srv, sizeof srv) != (ssize_t)sizeof srv)
        die("read endpoint");
    printf("BENCH_BOTTLENECK S=%d clients=", s);
    for (int i = 0; i < NCLIENTS; i++) {
        pid_t c = fork();
        if (c == 0)
            client_child(srv, i + 1);
        printf("%s%d", i ? "," : "", c);
        fflush(stdout);
    }
    printf("\n");
    fflush(stdout);
    /* 12 messages x 250 ms = ~3 s of server work; wait past it. */
    sleep_ms(6000);
    printf("BENCH_BOTTLENECK_DONE\n");
    fflush(stdout);
    for (;;)
        sleep_ms(1000);
    return 0;
}
