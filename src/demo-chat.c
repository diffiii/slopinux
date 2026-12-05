/*
 * Throwaway demo program for the three-machine network demo (not part of Slopinux).
 *
 *   demo-chat serve NAME PORT          accept connections, print each message, reply
 *   demo-chat send NAME ADDR PORT MSG  connect (retrying), send MSG, print the reply
 *
 * Output goes to stdout and is copied to /dev/ttyS0 for the serial log.
 */

#include <arpa/inet.h>
#include <errno.h>
#include <fcntl.h>
#include <netinet/in.h>
#include <stdio.h>
#include <string.h>
#include <sys/socket.h>
#include <time.h>
#include <unistd.h>

static int serial = -1;

static void say(const char *text)
{
    (void)fputs(text, stdout);
    (void)fflush(stdout);
    if (serial >= 0)
        (void)write(serial, text, strlen(text));
}

static int parse_port(const char *s)
{
    int port = 0;

    if (*s == '\0')
        return -1;
    for (; *s != '\0'; s++) {
        if (*s < '0' || *s > '9' || port > 6553)
            return -1;
        port = port * 10 + (*s - '0');
    }
    return port >= 1 && port <= 65535 ? port : -1;
}

static int serve(const char *name, int port)
{
    struct sockaddr_in me;
    int one = 1;
    int fd = socket(AF_INET, SOCK_STREAM, 0);
    char line[400];

    if (fd < 0)
        return 1;
    memset(&me, 0, sizeof me);
    me.sin_family = AF_INET;
    me.sin_port = htons((uint16_t)port);
    if (setsockopt(fd, SOL_SOCKET, SO_REUSEADDR, &one, sizeof one) < 0 ||
        bind(fd, (struct sockaddr *)&me, sizeof me) < 0 || listen(fd, 8) < 0) {
        (void)snprintf(line, sizeof line, "demo-chat: listen: %s\n", strerror(errno));
        say(line);
        return 1;
    }
    for (;;) {
        struct sockaddr_in peer;
        socklen_t len = sizeof peer;
        char msg[200];
        char from[INET_ADDRSTRLEN];
        ssize_t n;
        int c = accept(fd, (struct sockaddr *)&peer, &len);

        if (c < 0)
            continue;
        n = read(c, msg, sizeof msg - 1);
        if (n > 0) {
            msg[n] = '\0';
            for (ssize_t i = 0; i < n; i++)
                if (msg[i] == '\n' || (unsigned char)msg[i] < 32)
                    msg[i] = ' ';
            (void)inet_ntop(AF_INET, &peer.sin_addr, from, sizeof from);
            (void)snprintf(line, sizeof line, "  [chat] %s received from %s: \"%s\"\n",
                           name, from, msg);
            say(line);
            (void)snprintf(line, sizeof line, "%s got your message", name);
            (void)write(c, line, strlen(line));
        }
        (void)close(c);
    }
}

static int send_msg(const char *name, const char *addr, int port, const char *msg)
{
    struct sockaddr_in to;
    char line[400];
    char reply[200];
    ssize_t n;
    int fd = -1;

    memset(&to, 0, sizeof to);
    to.sin_family = AF_INET;
    to.sin_port = htons((uint16_t)port);
    if (inet_pton(AF_INET, addr, &to.sin_addr) != 1)
        return 2;
    for (int tries = 0; tries < 20; tries++) {
        fd = socket(AF_INET, SOCK_STREAM, 0);
        if (fd < 0)
            return 1;
        if (connect(fd, (struct sockaddr *)&to, sizeof to) == 0)
            break;
        (void)close(fd);
        fd = -1;
        struct timespec ts = { 1, 0 };
        (void)nanosleep(&ts, NULL);
    }
    if (fd < 0) {
        say("demo-chat: could not connect\n");
        return 1;
    }
    (void)snprintf(line, sizeof line, "  [chat] %s -> %s:%d \"%s\"\n", name, addr, port, msg);
    say(line);
    (void)write(fd, msg, strlen(msg));
    (void)shutdown(fd, SHUT_WR);
    n = read(fd, reply, sizeof reply - 1);
    if (n < 0)
        n = 0;
    reply[n] = '\0';
    (void)snprintf(line, sizeof line, "  [chat] reply: \"%s\"\n", reply);
    say(line);
    (void)close(fd);
    return 0;
}

int main(int argc, char **argv)
{
    serial = open("/dev/ttyS0", O_WRONLY | O_CLOEXEC);
    if (argc == 4 && strcmp(argv[1], "serve") == 0 && parse_port(argv[3]) > 0)
        return serve(argv[2], parse_port(argv[3]));
    if (argc == 6 && strcmp(argv[1], "send") == 0 && parse_port(argv[4]) > 0)
        return send_msg(argv[2], argv[3], parse_port(argv[4]), argv[5]);
    (void)fputs("usage: demo-chat serve NAME PORT | send NAME ADDR PORT MSG\n", stderr);
    return 2;
}
