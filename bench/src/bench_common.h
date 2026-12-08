/* bench_common.h — shared helpers for the IPC Lens ground-truth bench.
 *
 * Every scenario in this directory is a *generating harness*: the label
 * of the .kev it produces comes from how the scenario is built (this
 * code), never from the detector's output (design §7.2).
 */
#ifndef BENCH_COMMON_H
#define BENCH_COMMON_H

#include <errno.h>
#include <pthread.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/neutrino.h>
#include <sys/syspage.h>
#include <time.h>
#include <unistd.h>

/* One bench message. work_ms asks the server to burn that much CPU
 * before replying, so blocking windows are controlled by the harness. */
typedef struct {
    uint32_t seq;
    uint32_t work_ms;
} bench_msg_t;

typedef struct {
    int32_t status;
    uint32_t seq;
} bench_reply_t;

/* (pid, chid) a server child publishes so the launcher can hand it to
 * client children (all children inherit the launcher's memory at fork,
 * but the channel only exists after the server child creates it, so it
 * travels over a pipe). */
typedef struct {
    pid_t pid;
    int chid;
} bench_endpoint_t;

static inline void die(const char *what) {
    fprintf(stderr, "bench: %s failed: %s\n", what, strerror(errno));
    _exit(1);
}

/* Set the calling thread's priority (SCHED_FIFO). Guest runs as root. */
static inline void set_my_priority(int prio) {
    struct sched_param sp;
    memset(&sp, 0, sizeof sp);
    sp.sched_priority = prio;
    if (pthread_setschedparam(pthread_self(), SCHED_FIFO, &sp) != 0)
        die("pthread_setschedparam");
}

/* Busy-burn ~ms milliseconds of CPU. ClockCycles() is an inline
 * rdtsc on x86_64 (no kernel entry), so a burn loop adds almost no
 * trace volume of its own. */
static inline void burn_ms(uint32_t ms) {
    uint64_t cps = SYSPAGE_ENTRY(qtime)->cycles_per_sec;
    uint64_t target = ClockCycles() + (cps / 1000) * ms;
    while (ClockCycles() < target) {
        /* spin */
    }
}

static inline uint64_t cycles_per_sec(void) {
    return SYSPAGE_ENTRY(qtime)->cycles_per_sec;
}

static inline void sleep_ms(uint32_t ms) {
    struct timespec ts;
    ts.tv_sec = ms / 1000;
    ts.tv_nsec = (long)(ms % 1000) * 1000000L;
    nanosleep(&ts, NULL);
}

/* Server loop: receive bench_msg_t, burn work_ms, reply. Runs forever;
 * the launcher kills it after the capture window. */
static inline void bench_server_loop(int chid) {
    bench_msg_t msg;
    bench_reply_t rep;
    for (;;) {
        int rcvid = MsgReceive(chid, &msg, sizeof msg, NULL);
        if (rcvid < 0)
            die("MsgReceive");
        if (msg.work_ms)
            burn_ms(msg.work_ms);
        rep.status = 0;
        rep.seq = msg.seq;
        if (MsgReply(rcvid, 0, &rep, sizeof rep) < 0)
            die("MsgReply");
    }
}

static inline int bench_connect(pid_t pid, int chid) {
    int coid = ConnectAttach(0, pid, chid, _NTO_SIDE_CHANNEL, 0);
    if (coid < 0)
        die("ConnectAttach");
    return coid;
}

static inline void bench_send(int coid, uint32_t seq, uint32_t work_ms) {
    bench_msg_t msg;
    bench_reply_t rep;
    msg.seq = seq;
    msg.work_ms = work_ms;
    if (MsgSend(coid, &msg, sizeof msg, &rep, sizeof rep) < 0)
        die("MsgSend");
}

#endif /* BENCH_COMMON_H */
