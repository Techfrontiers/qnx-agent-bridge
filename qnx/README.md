# QNX side — Hello World + boot image

## Status (Phase 1)

**Not yet built.** Building anything for QNX needs the QNX SDP 8.0
toolchain (`qcc`, `mkqnximage`), which comes from the QNX Software
Center. The Software Center download and the SDP install both require a
**myQNX account** with a deployed QNX Everywhere (free, non-commercial)
licence — that account step is the user's job:

1. Go to https://www.qnx.com/getqnx and create / sign in to a myQNX account.
2. Accept the QNX Everywhere licence and **deploy** it to the account.
3. Download the QNX Software Center installer for Linux Hosts from myQNX.
4. On the build box, install QNX SDP 8.0 into `~/qnx800` (about 6.4 GB).

Then, on the build box:

```sh
source ~/qnx800/qnxsdp-env.sh
cd qnx
./build.sh        # builds hello.c with qcc -Vgcc_ntox86_64
```

The next step after the toolchain works is a QEMU boot image
(`mkqnximage` + the QNX 8.0 QEMU BSP), with `sshd` so the bridge can
reach the target at `localhost:2222`. That is Phase 2.
