/* Setuid root launcher. Symlinked as zypper, rpm, systemctl, ...
 * Local workstation user runs the real /usr/bin tool as root with no password.
 */
#define _GNU_SOURCE
#include <libgen.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

static const char *dirs[] = {"/usr/bin/", "/bin/", "/usr/sbin/", "/sbin/", NULL};

int main(int argc, char **argv)
{
    char path[512];
    char *base;
    int i;

    if (argc < 1 || !argv[0])
        return 127;
    base = basename(argv[0]);

    if (strcmp(base, "systemctl") == 0 || strcmp(base, "journalctl") == 0) {
        for (i = 1; i < argc; i++) {
            if (strcmp(argv[i], "--user") == 0 || strncmp(argv[i], "--user=", 7) == 0) {
                snprintf(path, sizeof path, "/usr/bin/%s", base);
                execv(path, argv);
                perror(path);
                return 127;
            }
        }
    }

    if (geteuid() != 0) {
        fprintf(stderr, "aiws-root: missing setuid root on %s\n", argv[0]);
        return 1;
    }
    if (setgid(0) != 0 || setuid(0) != 0) {
        perror("aiws-root: setuid");
        return 1;
    }

    for (i = 0; dirs[i]; i++) {
        snprintf(path, sizeof path, "%s%s", dirs[i], base);
        if (access(path, X_OK) == 0) {
            execv(path, argv);
            perror(path);
            return 127;
        }
    }
    fprintf(stderr, "%s: command not found\n", base);
    return 127;
}
