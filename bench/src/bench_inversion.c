/* bench_inversion.c — bench class A (fault) and control Neg-2.
 *
 *   ./bench_inversion fixed    -> class A: channel created WITH
 *                                 _NTO_CHF_FIXED_PRIORITY (inheritance
 *                                 disabled, design §4.2 Fault A)
 *   ./bench_inversion inherit  -> Neg-2: identical workload, default
 *                                 channel (priority inheritance ON)
 *
 * Cast (separate processes, SCHED_FIFO priorities):
 *   S  server, prio 10 — receives, burns work_ms, replies.
 *   M  two CPU hogs, prio 20 — spin for 3 s starting at +0.5 s.
 *   F  two flooders, prio 5 — a few zero-work sends (texture only).
 *   H  high client, prio 30 — at +1.0 s sends one 20 ms request and
 *      measures its own blocking time in kernel cycles.
 *
 * Ground truth (from construction):
 *   fixed:   H waits ~2.5 s: S can only run at prio 10, and the two
 *            prio-20 hogs hold both CPUs until +3.5 s. The inversion
 *            signature (client 30 waits on server stuck at 10 while
 *            mediums at 20 run) is physically present in the trace.
 *   inherit: S inherits prio 30 the moment it receives H's message,
 *            preempts the hogs, and replies in ~20 ms. Inheritance is
 *            observable in the trace; no inversion signature exists.
 *
 * The launcher prints BENCH_INVERSION mode=<mode> H=<pid> S=<pid> and,
 * after H reports through a pipe, H_BLOCK_CYCLES=<n> H_BLOCK_SEC=<f>.
 */
#include "bench_common.h"

#define PRIO_SERVER 10
#define PRIO_HOG 20
#define PRIO_FLOODER 5
#define PRIO_HIGH 30

static int ep_pipe[2];     /* server publishes (pid, chid) */
static int result_pipe[2]; /* H reports its measured block cycles */

static void server_child(int fixed) {
    set_my_priority(PRIO_SERVER);
    bench_endpoint_t ep;
    ep.pid = getpid();
    ep.chid = ChannelCreate(fixed ? _NTO_CHF_FIXED_PRIORITY : 0);
    if (ep.chid < 0)
        die("ChannelCreate");
    if (write(ep_pipe[1], &ep, sizeof ep) != (ssize_t)sizeof ep)
        die("write endpoint");
    printf("S pid=%d prio=%d chid=%d fixed=%d\n", getpid(),
           PRIO_SERVER, ep.chid, fixed);
    fflush(stdout);
    bench_server_loop(ep.chid);
    _exit(0);
}

static void hog_child(int id) {
    set_my_priority(PRIO_HOG);
    sleep_ms(500);
    printf("M%d pid=%d prio=%d: hogging 3000 ms\n", id, getpid(),
           PRIO_HOG);
    fflush(stdout);
    burn_ms(3000);
    printf("M%d pid=%d: done\n", id, getpid());
    fflush(stdout);
    _exit(0);
}

static void flooder_child(bench_endpoint_t srv, int id) {
    set_my_priority(PRIO_FLOODER);
    int coid = bench_connect(srv.pid, srv.chid);
    sleep_ms(200);
    for (uint32_t i = 0; i < 20; i++) {
        bench_send(coid, 100 + i, 0);
        sleep_ms(40);
    }
    printf("F%d pid=%d: done\n", id, getpid());
    fflush(stdout);
    _exit(0);
}

static void high_child(bench_endpoint_t srv) {
    set_my_priority(PRIO_HIGH);
    int coid = bench_connect(srv.pid, srv.chid);
    sleep_ms(1000);
    uint64_t t0 = ClockCycles();
    bench_send(coid, 999, 20);
    uint64_t t1 = ClockCycles();
    uint64_t delta = t1 - t0;
    if (write(result_pipe[1], &delta, sizeof delta)
            != (ssize_t)sizeof delta)
        die("write result");
    printf("H pid=%d prio=%d: reply after %llu cycles\n", getpid(),
           PRIO_HIGH, (unsigned long long)delta);
    fflush(stdout);
    _exit(0);
}

int main(int argc, char **argv) {
    if (argc < 2
        || (strcmp(argv[1], "fixed") != 0
            && strcmp(argv[1], "inherit") != 0)) {
        fprintf(stderr, "usage: %s fixed|inherit\n", argv[0]);
        return 2;
    }
    int fixed = strcmp(argv[1], "fixed") == 0;
    if (pipe(ep_pipe) < 0 || pipe(result_pipe) < 0)
        die("pipe");

    pid_t s = fork();
    if (s == 0)
        server_child(fixed);
    bench_endpoint_t srv;
    if (read(ep_pipe[0], &srv, sizeof srv) != (ssize_t)sizeof srv)
        die("read endpoint");

    pid_t m1 = fork();
    if (m1 == 0)
        hog_child(1);
    pid_t m2 = fork();
    if (m2 == 0)
        hog_child(2);
    pid_t f1 = fork();
    if (f1 == 0)
        flooder_child(srv, 1);
    pid_t f2 = fork();
    if (f2 == 0)
        flooder_child(srv, 2);
    pid_t h = fork();
    if (h == 0)
        high_child(srv);

    printf("BENCH_INVERSION mode=%s S=%d M=%d,%d F=%d,%d H=%d\n",
           argv[1], s, m1, m2, f1, f2, h);
    fflush(stdout);

    uint64_t delta = 0;
    if (read(result_pipe[0], &delta, sizeof delta)
            == (ssize_t)sizeof delta) {
        printf("H_BLOCK_CYCLES=%llu H_BLOCK_SEC=%.3f\n",
               (unsigned long long)delta,
               (double)delta / (double)cycles_per_sec());
        fflush(stdout);
    }
    /* Give hogs/flooders time to finish, then idle until killed. */
    sleep_ms(6000);
    printf("BENCH_INVERSION_DONE mode=%s\n", argv[1]);
    fflush(stdout);
    for (;;)
        sleep_ms(1000);
    return 0;
}
