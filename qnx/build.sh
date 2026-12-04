#!/bin/sh
# build.sh — build hello.c for QNX 8.0 (x86_64 QEMU target).
# REQUIRES: QNX SDP 8.0 installed (qcc on PATH). See qnx/README.md.
#   source ~/qnx800/qnxsdp-env.sh   (or wherever SDP 8.0 was installed)
#   ./build.sh
set -e
qcc -Vgcc_ntox86_64 -o hello hello.c
echo "Built: ./hello (QNX 8.0 x86_64)"
