/* hello.c — QNX Agent Bridge: Hello World for QNX 8.0.
 *
 * STATUS (Phase 1): NOT YET BUILT. Building this needs the QNX SDP 8.0
 * toolchain (qcc) from the QNX Software Center, which requires a myQNX
 * account + deployed QNX Everywhere licence. That account step is the
 * user's job (see README.md). Once SDP 8.0 is installed, run build.sh.
 */
#include <stdio.h>

int main(void)
{
    printf("Hello from QNX 8.0 — QNX Agent Bridge\n");
    return 0;
}
