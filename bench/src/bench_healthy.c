/* bench_healthy.c — negative control N1: normal client/server session.
 *
 * Server at prio 10, two clients at prio 10, 20 fast ping-pong
 * exchanges each (1 ms of server work). Every edge is short and
 * closes; the server runs at the clients' own priority, so no
 * inversion signature can exist, and there is no cycle.
 *
 * Ground truth: the detectors MUST stay silent (0 findings).
 * (traces/first.kev already plays this role for a boot session; this
 * generator produces the same shape on demand, under the harness.)
 */
#include "bench_common.h"

#define PRIO_ALL 10
#define NCLIENTS 2
#define MSGS_PER_CLIENT 20

static int ep_pipe[2];

static void server_child(void) {
    set_my_priority(PRIO_ALL);
    bench_endpoint_t ep;
    ep.pid = getpid();
    ep.chid = ChannelCreate(0);
    if (ep.chid < 0)
        die("ChannelCreate");
    if (write(ep_pipe[1], &ep, sizeof ep) != (ssize_t)sizeof ep)
        die("write endpoint");
    printf("S pid=%d prio=%d chid=%d\n", getpid(), PRIO_ALL, ep.chid);
    fflush(stdout);
    bench_server_loop(ep.chid);
    _exit(0);
}

static void client_child(bench_endpoint_t srv, int id) {
    set_my_priority(PRIO_ALL);
    int coid = bench_connect(srv.pid, srv.chid);
    for (uint32_t i = 0; i < MSGS_PER_CLIENT; i++)
        bench_send(coid, (uint32_t)id * 1000 + i, 1);
    printf("C%d pid=%d: %d exchanges done\n", id, getpid(),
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
    printf("BENCH_HEALTHY S=%d clients=", s);
    for (int i = 0; i < NCLIENTS; i++) {
        pid_t c = fork();
        if (c == 0)
            client_child(srv, i + 1);
        printf("%s%d", i ? "," : "", c);
        fflush(stdout);
    }
    printf("\n");
    fflush(stdout);
    sleep_ms(3000);
    printf("BENCH_HEALTHY_DONE\n");
    fflush(stdout);
    for (;;)
        sleep_ms(1000);
    return 0;
}
