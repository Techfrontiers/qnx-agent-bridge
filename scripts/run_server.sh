#!/bin/sh
# run_server.py — run the MCP server (mock target by default).
#   ./scripts/run_server.sh
# Real target: QNX_TARGET=ssh QNX_SSH_HOST=127.0.0.1 QNX_SSH_PORT=2222 ./scripts/run_server.sh
set -e
cd "$(dirname "$0")/.."
exec python3 -m qnx_agent_bridge
