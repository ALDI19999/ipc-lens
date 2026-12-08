/*
 * ipcctl.c — IPC Lens target agent: /dev/ipcctl (design §8.2).
 *
 * A small QNX 8.0 resource manager that lets bench scenarios and shell
 * scripts stamp markers into the *same* kernel trace stream that
 * tracelogger records, so a .kev capture carries its own scenario
 * boundaries:
 *
 *   echo "BEGIN inversion-fixed"  > /dev/ipcctl
 *   echo "CHID 5 bench_server"    > /dev/ipcctl
 *   echo "MARK midpoint"          > /dev/ipcctl
 *   echo "END inversion-fixed"    > /dev/ipcctl
 *   cat /dev/ipcctl               # status: counts + channel registry
 *
 * Each accepted command inserts a user string trace event
 * (TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, ...), class USER in the
 * .kev stream) whose payload is "IPCLENS <CMD> <args>", so both the
 * SDP traceprinter and the IPC Lens parser (which now names class 6
 * "USER") can find the boundaries after the fact.
 *
 * Least privilege (design §8.3): after the device is attached, the
 * agent denies + locks the procmgr abilities it does not need (spawn,
 * fork, reboot, clock-set, setuid/setgid and their spawn variants) in
 * both the root and non-root domains, then emits an "agent-ready"
 * marker. A compromised agent cannot regain them (PROCMGR_AOP_LOCK)
 * and cannot start helper processes.
 *
 * Device mode is 0600/root: plain permission checks are the first
 * layer; the secpol policy in ipcctl.secpol is the second (it can
 * deny even root processes whose type lacks the path permission).
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <errno.h>
#include <sys/iofunc.h>
#include <sys/dispatch.h>
#include <sys/procmgr.h>
#include <sys/trace.h>

#define IPCTL_PATH "/dev/ipcctl"

/* User trace event ids (range _NTO_TRACE_USERFIRST.._NTO_TRACE_USERLAST). */
#define EVT_MARK  (_NTO_TRACE_USERFIRST + 0x200)
#define EVT_BEGIN (_NTO_TRACE_USERFIRST + 0x201)
#define EVT_END   (_NTO_TRACE_USERFIRST + 0x202)
#define EVT_CHID  (_NTO_TRACE_USERFIRST + 0x203)

#define MAX_CHID 64

static unsigned long n_mark, n_begin, n_end, n_chid, n_bad;
static int abilities_locked; /* 0 = not attempted, 1 = locked, -1 = failed */

static struct {
    int used;
    int chid;
    char name[48];
} chid_registry[MAX_CHID];

static void emit(unsigned event, const char *text)
{
    char buf[160];
    snprintf(buf, sizeof buf, "IPCLENS %s", text);
    TraceEvent(_NTO_TRACE_INSERTUSRSTREVENT, (int)event, buf);
}

static int handle_command(char *line)
{
    /* Strip trailing CR/LF/space. */
    size_t len = strlen(line);
    while (len > 0 && (line[len - 1] == '\n' || line[len - 1] == '\r' ||
                       line[len - 1] == ' ' || line[len - 1] == '\t'))
        line[--len] = '\0';
    if (len == 0)
        return EOK;

    if (strncmp(line, "MARK ", 5) == 0 && line[5]) {
        emit(EVT_MARK, line);
        n_mark++;
        return EOK;
    }
    if (strncmp(line, "BEGIN ", 6) == 0 && line[6]) {
        emit(EVT_BEGIN, line);
        n_begin++;
        return EOK;
    }
    if (strncmp(line, "END ", 4) == 0 && line[4]) {
        emit(EVT_END, line);
        n_end++;
        return EOK;
    }
    if (strncmp(line, "CHID ", 5) == 0) {
        int chid;
        char name[48];
        if (sscanf(line + 5, "%d %47s", &chid, name) == 2) {
            int i;
            for (i = 0; i < MAX_CHID; i++) {
                if (!chid_registry[i].used) {
                    chid_registry[i].used = 1;
                    chid_registry[i].chid = chid;
                    snprintf(chid_registry[i].name,
                             sizeof chid_registry[i].name, "%s", name);
                    break;
                }
            }
            emit(EVT_CHID, line);
            n_chid++;
            return EOK;
        }
    }
    n_bad++;
    return EINVAL;
}

static int io_write(resmgr_context_t *ctp, io_write_t *msg,
                    iofunc_ocb_t *ocb)
{
    int nbytes;
    char buf[256];

    (void)ocb;
    if (msg->i.xtype != _IO_XTYPE_NONE)
        return ENOSYS;
    nbytes = (int)msg->i.nbytes;
    if (nbytes <= 0) {
        _IO_SET_WRITE_NBYTES(ctp, 0);
        return EOK;
    }
    if (nbytes > (int)sizeof buf - 1)
        nbytes = (int)sizeof buf - 1;
    if (resmgr_msgread(ctp, buf, nbytes, sizeof msg->i) < 0)
        return errno;
    buf[nbytes] = '\0';

    {
        int rc = handle_command(buf);
        if (rc != EOK)
            return rc;
    }
    _IO_SET_WRITE_NBYTES(ctp, nbytes);
    return EOK;
}

static int build_status(char *out, size_t size)
{
    int n = snprintf(out, size,
                     "ipcctl: marks=%lu begins=%lu ends=%lu chids=%lu "
                     "bad=%lu abilities_locked=%d\n",
                     n_mark, n_begin, n_end, n_chid, n_bad,
                     abilities_locked);
    int i;
    for (i = 0; i < MAX_CHID && n > 0 && (size_t)n < size; i++) {
        if (chid_registry[i].used)
            n += snprintf(out + n, size - (size_t)n, "chid %d %s\n",
                          chid_registry[i].chid, chid_registry[i].name);
    }
    return n;
}

static int io_read(resmgr_context_t *ctp, io_read_t *msg,
                   iofunc_ocb_t *ocb)
{
    static char status[4096];
    int status_len;
    int n;

    if (ocb->offset == 0)
        status_len = build_status(status, sizeof status);
    else
        status_len = (int)strlen(status);

    n = status_len - (int)ocb->offset;
    if (n <= 0 || msg->i.nbytes == 0) {
        _IO_SET_READ_NBYTES(ctp, 0);
        return EOK;
    }
    if (n > (int)msg->i.nbytes)
        n = (int)msg->i.nbytes;
    ocb->offset += n;
    _IO_SET_READ_NBYTES(ctp, n);
    return _RESMGR_PTR(ctp, status + ocb->offset - n, n);
}

/*
 * Deny + lock every ability this agent does not need, in both domains.
 * Issued as two calls (root domain, then non-root). Any failure is
 * reported, never hidden: the agent keeps serving (its job is trace
 * marking) but abilities_locked stays -1 so the status read tells the
 * truth.
 */
static int lock_down(void)
{
    const unsigned deny = PROCMGR_AOP_DENY | PROCMGR_AOP_LOCK;
    int rc1 = procmgr_ability(0,
        PROCMGR_ADN_ROOT | deny | PROCMGR_AID_SPAWN,
        PROCMGR_ADN_ROOT | deny | PROCMGR_AID_FORK,
        PROCMGR_ADN_ROOT | deny | PROCMGR_AID_REBOOT,
        PROCMGR_ADN_ROOT | deny | PROCMGR_AID_CLOCKSET,
        PROCMGR_ADN_ROOT | deny | PROCMGR_AID_SETUID,
        PROCMGR_ADN_ROOT | deny | PROCMGR_AID_SETGID,
        PROCMGR_ADN_ROOT | deny | PROCMGR_AID_SPAWN_SETUID,
        PROCMGR_ADN_ROOT | deny | PROCMGR_AID_SPAWN_SETGID,
        PROCMGR_AID_EOL);
    int rc2 = procmgr_ability(0,
        PROCMGR_ADN_NONROOT | deny | PROCMGR_AID_SPAWN,
        PROCMGR_ADN_NONROOT | deny | PROCMGR_AID_FORK,
        PROCMGR_ADN_NONROOT | deny | PROCMGR_AID_REBOOT,
        PROCMGR_ADN_NONROOT | deny | PROCMGR_AID_CLOCKSET,
        PROCMGR_ADN_NONROOT | deny | PROCMGR_AID_SETUID,
        PROCMGR_ADN_NONROOT | deny | PROCMGR_AID_SETGID,
        PROCMGR_ADN_NONROOT | deny | PROCMGR_AID_SPAWN_SETUID,
        PROCMGR_ADN_NONROOT | deny | PROCMGR_AID_SPAWN_SETGID,
        PROCMGR_AID_EOL);
    if (rc1 != 0 || rc2 != 0) {
        fprintf(stderr, "ipcctl: procmgr_ability lock-down failed "
                "rc=%d/%d errno=%d\n", rc1, rc2, errno);
        return -1;
    }
    return 1;
}

int main(void)
{
    resmgr_connect_funcs_t connect_funcs;
    resmgr_io_funcs_t io_funcs;
    iofunc_attr_t attr;
    resmgr_attr_t rattr;
    dispatch_t *dpp;
    dispatch_context_t *ctp;

    memset(&rattr, 0, sizeof rattr);
    rattr.nparts_max = 1;
    rattr.msg_max_size = 2048;

    iofunc_func_init(_RESMGR_CONNECT_NFUNCS, &connect_funcs,
                     _RESMGR_IO_NFUNCS, &io_funcs);
    io_funcs.read = io_read;
    io_funcs.write = io_write;
    iofunc_attr_init(&attr, S_IFCHR | 0600, NULL, NULL);

    dpp = dispatch_create();
    if (dpp == NULL) {
        perror("ipcctl: dispatch_create");
        return EXIT_FAILURE;
    }
    if (resmgr_attach(dpp, &rattr, IPCTL_PATH, _FTYPE_ANY, 0,
                      &connect_funcs, &io_funcs, &attr) == -1) {
        perror("ipcctl: resmgr_attach " IPCTL_PATH);
        return EXIT_FAILURE;
    }

    abilities_locked = lock_down();
    emit(EVT_MARK, abilities_locked == 1
                   ? "MARK agent-ready abilities=locked"
                   : "MARK agent-ready abilities=LOCKDOWN-FAILED");
    n_mark++;
    printf("ipcctl: serving %s (abilities_locked=%d)\n",
           IPCTL_PATH, abilities_locked);
    fflush(stdout);

    ctp = dispatch_context_alloc(dpp);
    for (;;) {
        if ((ctp = dispatch_block(ctp)) == NULL)
            continue;
        dispatch_handler(ctp);
    }
    return EXIT_SUCCESS;
}
