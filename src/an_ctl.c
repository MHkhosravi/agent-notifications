/* Ultra-fast zero-dependency Unix socket client for agent-notify-daemon. */
#define _POSIX_C_SOURCE 200809L

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <sys/un.h>
#include <unistd.h>

static int is_allowed_cmd(const char *cmd) {
    static const char *const allowed[] = {
        "toggle_bar", "show_bar", "hide_bar", "toggle_picker",
        "go_back", "clear_all", "undo_clear", "status", NULL
    };
    for (int i = 0; allowed[i] != NULL; i++) {
        if (strcmp(cmd, allowed[i]) == 0) {
            return 1;
        }
    }
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 2 || !is_allowed_cmd(argv[1])) {
        fprintf(stderr, "Usage: an-ctl <toggle_bar|show_bar|hide_bar|toggle_picker|go_back|clear_all|undo_clear|status>\n");
        return 2;
    }
    const char *cmd = argv[1];
    const char *runtime = getenv("XDG_RUNTIME_DIR");
    char sock_path[256];
    if (runtime && runtime[0] != '\0') {
        if (snprintf(sock_path, sizeof(sock_path), "%s/agent-notify-daemon.sock", runtime) >= (int)sizeof(sock_path)) {
            return 1;
        }
    } else {
        if (snprintf(sock_path, sizeof(sock_path), "/run/user/%lu/agent-notify-daemon.sock", (unsigned long)getuid()) >= (int)sizeof(sock_path)) {
            return 1;
        }
    }

    int fd = socket(AF_UNIX, SOCK_STREAM, 0);
    if (fd < 0) {
        return 1;
    }

    struct timeval tv;
    tv.tv_sec = 1;
    tv.tv_usec = 0;
    setsockopt(fd, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
    setsockopt(fd, SOL_SOCKET, SO_SNDTIMEO, &tv, sizeof(tv));

    struct sockaddr_un addr;
    memset(&addr, 0, sizeof(addr));
    addr.sun_family = AF_UNIX;
    if (strlen(sock_path) >= sizeof(addr.sun_path)) {
        close(fd);
        return 1;
    }
    strncpy(addr.sun_path, sock_path, sizeof(addr.sun_path) - 1);

    if (connect(fd, (struct sockaddr *)&addr, sizeof(addr)) < 0) {
        close(fd);
        return 1;
    }

    char msg[128];
    int mlen = snprintf(msg, sizeof(msg), "{\"cmd\":\"%s\"}\n", cmd);
    if (mlen <= 0 || write(fd, msg, (size_t)mlen) != (ssize_t)mlen) {
        close(fd);
        return 1;
    }

    char buf[4096];
    ssize_t n = read(fd, buf, sizeof(buf) - 1);
    close(fd);
    if (n <= 0) {
        return 1;
    }
    buf[n] = '\0';

    if (strcmp(cmd, "status") == 0) {
        fputs(buf, stdout);
    }
    return 0;
}
