# QNX side — Hello World + boot image + heartbeat service

## Status (Phase 3 — DONE 6 Dec 2026)

- QNX SDP 8.0 installed on the build box (`/root/qnx800`, 3.6 GB).
- `hello.c` builds with `qcc -Vgcc_ntox86_64` and runs on the live
  QNX 8.0 target (`/data/hello` → "Hello from QNX 8.0").
- QEMU boot image built with `mkqnximage` (QNX 8.0.0, x86_64, sshd)
  in `../qemu-image/`; it boots on the build box (QEMU 8.2.2 + KVM)
  and `sshd` answers on host port 2223 (forwarded to guest 22).
  Root login uses the box key `/root/.ssh/id_ed25519`
  (`--ssh-ident` at image build time).
- `heartbeat.c` (Phase 3 demo service) builds with the same toolchain
  and runs on the live target at `/data/qnx-heartbeat`: it appends a
  heartbeat line to `/data/heartbeat.log` every 5 seconds until killed
  with `slay qnx-heartbeat`. It is the only service the MCP bridge is
  allowed to control (see `../src/qnx_agent_bridge/target.py`).

Build Hello World (on the build box):

```sh
source ~/qnx800/qnxsdp-env.sh
cd qnx
./build.sh        # builds hello.c with qcc -Vgcc_ntox86_64
```

Build + deploy the heartbeat service (guest must be booted):

```sh
source ~/qnx800/qnxsdp-env.sh
cd qnx
./build-heartbeat.sh   # builds heartbeat.c, scp to /data/qnx-heartbeat
```

Control it by hand on the target (what the bridge does via MCP):

```sh
ssh -p 2223 root@127.0.0.1
on -d /data/qnx-heartbeat   # start (detached)
pidin | grep heartbeat      # check it is running
cat /data/heartbeat.log     # heartbeat lines, one every 5 s
slay qnx-heartbeat          # stop
```

Rebuild the QEMU image (on the build box):

```sh
cd ../qemu-image
source ~/qnx800/qnxsdp-env.sh
mkqnximage --type=qemu --ssh-ident=/root/.ssh/id_ed25519.pub \
  --hostname=qnx-qemu --noprompt
```

Boot it (host port 2223 → guest 22; port 2222 is taken on the
NexNodo box by its own SSH forwarder):

```sh
cd ../qemu-image
setsid qemu-system-x86_64 -smp 2 --enable-kvm --cpu host -m 1G \
  -drive file=output/disk-qemu.vmdk,if=ide,id=drv0 \
  -netdev user,id=net0,hostfwd=tcp::2223-:22 \
  -device virtio-net-pci,netdev=net0 \
  -object rng-random,filename=/dev/urandom,id=rng0 \
  -device virtio-rng-pci,rng=rng0 \
  -kernel output/ifs.bin -nographic -serial file:output/qemu.out \
  >/dev/null 2>&1 < /dev/null &
ssh -p 2223 -o BatchMode=yes root@127.0.0.1 hostname  # qnx-qemu
```
