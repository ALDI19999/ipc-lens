/*
 * ipcctl_client.c — secpol policy test client for /dev/ipcctl (§8.3).
 *
 * Opens the agent device, writes one command line (argv[1..] joined
 * with spaces, default "MARK client"), reads the status back and
 * prints a machine-checkable verdict:
 *
 *   CLIENT label=<argv0-tag> connect=OK  write=OK read=OK
 *   CLIENT label=<argv0-tag> connect=FAIL errno=<n> (<strerror>)
 *
 * The connect is the operation the secpol channel rule governs:
 * a client whose type holds a `channel { connect }` grant for the
 * agent's type succeeds; a type without the grant is refused by the
 * kernel at open() time even though it runs as root and the device
 * node is mode 0600 owned by root (same uid — file permissions
 * alone would ALLOW this open; only the policy can deny it).
 *
 * Exit status: 0 on full success, 2 on connect failure, 3 on
 * write/read failure after a successful connect.
 */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <fcntl.h>
#include <errno.h>

#define IPCTL_PATH "/dev/ipcctl"

int main(int argc, char **argv)
{
    char cmd[200];
    char status[4096];
    const char *label = (argc > 1) ? argv[1] : "client";
    int fd, n, i;

    /* Command to write: argv[2..] joined, or a default MARK. */
    cmd[0] = '\0';
    if (argc > 2) {
        for (i = 2; i < argc; i++) {
            if (i > 2)
                strncat(cmd, " ", sizeof cmd - strlen(cmd) - 1);
            strncat(cmd, argv[i], sizeof cmd - strlen(cmd) - 1);
        }
    } else {
        snprintf(cmd, sizeof cmd, "MARK %s", label);
    }

    fd = open(IPCTL_PATH, O_RDWR);
    if (fd < 0) {
        printf("CLIENT label=%s connect=FAIL errno=%d (%s)\n",
               label, errno, strerror(errno));
        fflush(stdout);
        return 2;
    }
    printf("CLIENT label=%s connect=OK\n", label);

    n = (int)strlen(cmd);
    cmd[n++] = '\n';
    cmd[n] = '\0';
    if (write(fd, cmd, n) != n) {
        printf("CLIENT label=%s write=FAIL errno=%d (%s)\n",
               label, errno, strerror(errno));
        fflush(stdout);
        close(fd);
        return 3;
    }
    printf("CLIENT label=%s write=OK cmd=\"%s\"\n", label,
           cmd[0] ? strtok(cmd, "\n") : "");
    fflush(stdout);

    n = read(fd, status, sizeof status - 1);
    if (n < 0) {
        printf("CLIENT label=%s read=FAIL errno=%d (%s)\n",
               label, errno, strerror(errno));
        fflush(stdout);
        close(fd);
        return 3;
    }
    status[n] = '\0';
    printf("CLIENT label=%s read=OK status: %s", label, status);
    if (n == 0 || status[n - 1] != '\n')
        printf("\n");
    fflush(stdout);
    close(fd);
    return 0;
}
