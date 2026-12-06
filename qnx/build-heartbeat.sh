#!/bin/sh
# build-heartbeat.sh — build qnx-heartbeat for QNX 8.0 and deploy it to the
# live QEMU target at /data/qnx-heartbeat.
# REQUIRES: QNX SDP 8.0 installed (qcc on PATH) + QEMU guest booted.
#   source ~/qnx800/qnxsdp-env.sh
#   ./build-heartbeat.sh
set -e
qcc -Vgcc_ntox86_64 -o qnx-heartbeat heartbeat.c
echo "Built: ./qnx-heartbeat (QNX 8.0 x86_64)"
scp -P 2223 -o BatchMode=yes -o StrictHostKeyChecking=no \
    qnx-heartbeat root@127.0.0.1:/data/qnx-heartbeat
echo "Deployed: /data/qnx-heartbeat on qnx-qemu"
