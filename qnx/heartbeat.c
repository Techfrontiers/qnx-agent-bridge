/* heartbeat.c — QNX Agent Bridge Phase 3: demo service for the live QNX 8.0 target.
 *
 * A tiny long-running service: every 5 seconds it appends a heartbeat line
 * to /data/heartbeat.log. It does nothing else, so it is safe to start and
 * stop from the MCP bridge (qnx_service_control) without touching any
 * system service. Killed with SIGTERM (slay).
 *
 * Build (on the build box, SDP 8.0 installed):
 *   source ~/qnx800/qnxsdp-env.sh
 *   qcc -Vgcc_ntox86_64 -o qnx-heartbeat heartbeat.c
 * Deploy:
 *   scp -P 2223 qnx-heartbeat root@127.0.0.1:/data/qnx-heartbeat
 */
#include <stdio.h>
#include <time.h>
#include <unistd.h>

int main(void)
{
    FILE *log = fopen("/data/heartbeat.log", "a");
    if (log == NULL) {
        return 1;
    }
    for (;;) {
        fprintf(log, "heartbeat %lld\n", (long long)time(NULL));
        fflush(log);
        sleep(5);
    }
    return 0;
}
