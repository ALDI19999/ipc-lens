/* bench_deadlock.c — bench class B: genuine IPC deadlock.
 *
 * Two processes A and B, each with its own channel:
 *   1. A MsgSends "kick" to B. B is in MsgReceive, so B receives it
 *      and A blocks in REPLY on B.        (edge A -> B, server resolved)
 *   2. B, instead of replying, MsgSends "sub-request" to A. A is
 *      REPLY-blocked and never calls MsgReceive again, so B's message
 *      is never received and B blocks in SEND on A.
 *      (edge B -> A-process; the server thread can never be resolved,
 *      by construction — A never receives again)
 *   3. Neither can ever proceed: a true synchronous-IPC deadlock.
 *
 * Ground truth (from construction, not from any detector): a deadlock
 * exists between A and B; both wait-for edges stay open forever.
 *
 * The launcher prints the role->pid map and BENCH_DEADLOCK_FORMED,
 * then idles until the capture script kills it.
 */
#include "bench_common.h"

static int pipe_ab[2]; /* A publishes its endpoint here */
static int pipe_ba[2]; /* B publishes its endpoint here */

static bench_endpoint_t read_ep(int fd) {
    bench_endpoint_t ep;
    if (read(fd, &ep, sizeof ep) != (ssize_t)sizeof ep)
        die("read endpoint");
    return ep;
}

/* A: publish endpoint, then send the kick to B and block in REPLY. */
static void child_a(void) {
    bench_endpoint_t ep;
    ep.pid = getpid();
    ep.chid = ChannelCreate(0);
    if (ep.chid < 0)
        die("ChannelCreate");
    if (write(pipe_ab[1], &ep, sizeof ep) != (ssize_t)sizeof ep)
        die("write endpoint");
    bench_endpoint_t b = read_ep(pipe_ba[0]);
    int coid = bench_connect(b.pid, b.chid);
    printf("A pid=%d: sending kick to B pid=%d\n", getpid(), b.pid);
    fflush(stdout);
    /* Blocks in REPLY once B receives; B never replies. */
    bench_send(coid, 1, 0);
    printf("A: UNEXPECTED reply received - no deadlock\n");
    fflush(stdout);
    _exit(2);
}

/* B: publish endpoint, receive the kick, then send to A and block in
 * SEND forever (A never receives again). */
static void child_b(void) {
    bench_endpoint_t ep;
    ep.pid = getpid();
    ep.chid = ChannelCreate(0);
    if (ep.chid < 0)
        die("ChannelCreate");
    if (write(pipe_ba[1], &ep, sizeof ep) != (ssize_t)sizeof ep)
        die("write endpoint");
    bench_endpoint_t a = read_ep(pipe_ab[0]);
    bench_msg_t msg;
    printf("B pid=%d: waiting for kick on chid=%d\n", getpid(), ep.chid);
    fflush(stdout);
    int rcvid = MsgReceive(ep.chid, &msg, sizeof msg, NULL);
    if (rcvid < 0)
        die("MsgReceive");
    printf("B: got kick seq=%u; sending sub-request to A pid=%d\n",
           msg.seq, a.pid);
    fflush(stdout);
    int coid = bench_connect(a.pid, a.chid);
    /* A is REPLY-blocked on B and never receives: SEND-blocked forever.
     * The deadlock is now fully formed. */
    bench_send(coid, 2, 0);
    printf("B: UNEXPECTED reply received - no deadlock\n");
    fflush(stdout);
    _exit(2);
}

int main(void) {
    if (pipe(pipe_ab) < 0 || pipe(pipe_ba) < 0)
        die("pipe");
    pid_t a = fork();
    if (a == 0)
        child_a();
    pid_t b = fork();
    if (b == 0)
        child_b();
    printf("BENCH_DEADLOCK A=%d B=%d\n", a, b);
    fflush(stdout);
    sleep_ms(2000);
    printf("BENCH_DEADLOCK_FORMED A=%d B=%d\n", a, b);
    fflush(stdout);
    for (;;)
        sleep_ms(1000);
    return 0;
}
