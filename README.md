# QNX Agent Bridge

An MCP (Model Context Protocol) server that lets AI agents query and
control a live **QNX 8.0** system — in plain language.

> A factory robot running QNX starts overheating. Normally only a QNX
> expert with special tools can see inside it. With this bridge, an
> operator just asks an AI agent *"how is the robot doing?"* and the
> agent asks QNX through the bridge and answers in plain language.
> And when the agent finds a stuck service, it can restart it — through
> the same bridge.

Built for the **QNX Global Hackathon** (https://qnx.devpost.com/),
category **Developer Tooling & Host Tools**. Deadline: **16 Dec 2026
02:00 Bangkok**. Judging: 15–29 Jan 2027.

## What it does

| MCP tool | What the agent learns / does |
| --- | --- |
| `qnx_list_processes` | Processes on the QNX target (pid, name, state, priority, memory) |
| `qnx_system_resources` | RAM total/free/used, RAM used %, CPU count, uptime |
| `qnx_system_info` | Hostname, OS name/version, architecture |
| `qnx_service_control` | Start / stop / restart / status a service on the target (Phase 3) |

`qnx_service_control` takes `action` (`start`, `stop`, `restart`,
`status`) and `service` (currently only `qnx-heartbeat`, a demo
service that logs a heartbeat line every 5 seconds). QNX has no
systemd — a "service" here is a long-running process the bridge starts
detached (`on -d`) and stops (`slay`). System services (procnto,
sshd, drivers, slogger2) are **refused by design**: stopping them
would kill the target or the bridge's own SSH connection. Start/stop
are idempotent.

## Architecture

```
AI agent  ── MCP (stdio) ──▶  qnx-agent-bridge (this repo)
                                   │
                      ┌────────────┴────────────┐
                      ▼                         ▼
               MockQNXTarget            SSHQNXTarget
            (dev / tests, no         (real QNX 8.0 over SSH:
             QNX install needed)     pidin / pidin info / showmem,
                                     on / slay for services)
```

The bridge talks to the target through a small `QNXTarget` interface,
so the MCP layer is identical whether the target is the mock or a real
QNX 8.0 QEMU guest.

## QNX version & target

- **QNX:** SDP 8.0 / QNX 8.0.0 (QNX Everywhere, free non-commercial licence)
- **Target:** QEMU x86_64 guest (no hardware needed)
- **Host:** Ubuntu 24.04, QEMU 8.2.2 with KVM
- **Bridge language:** Python 3.10+ (MCP Python SDK v2, MCPServer)

## Status — Phase 3 DONE (6 Dec 2026)

- [x] QNX SDP 8.0 installed on the build box (`/root/qnx800`, 3.6 GB)
- [x] Hello World builds with the real QNX 8.0 toolchain
      (`qcc -Vgcc_ntox86_64`) and runs on the live QNX 8.0 target
      (`/data/hello` prints "Hello from QNX 8.0 — QNX Agent Bridge")
- [x] QEMU 8.2.2 boot image built with mkqnximage (QNX 8.0.0, x86_64,
      sshd) and boots on the build box (KVM)
- [x] `SSHQNXTarget` verified against the LIVE target: 21 real processes,
      real RAM (1023 MB total), real hostname/OS via `pidin` / `pidin info`
      over SSH (host port 2223 → guest 22)
- [x] MCP end-to-end probe passes against the live target: a real MCP
      client handshakes over stdio and calls all 4 tools, receiving live
      QNX data (`tests/test_mcp_client.py` with `QNX_TARGET=ssh`)
- [x] QEMU 8.2.2 installed on the build box (KVM available)
- [x] MCP server skeleton: 3 read tools, working against `MockQNXTarget`
- [x] `pidin` / `pidin info` / `showmem` parsers unit-tested
- [x] Phase 3 control tool: `qnx_service_control` (start/stop/restart/
      status) with an explicit allowlist — only `qnx-heartbeat` is
      controllable; system services are refused. Verified live: start
      makes the heartbeat appear in `pidin` (and in `/data/heartbeat.log`),
      stop removes it; the MCP probe checks both directions plus the
      sshd refusal.

Notes:
- `showmem` is not in the default mkqnximage QEMU image, so
  `SSHQNXTarget.system_resources()` falls back to `pidin info`
  (FreeMem/TotalMem) when `showmem` is missing. The `pidin info`
  parser matches both `Mb` and `MB`.
- On the NexNodo build box, host port 2222 is taken by the box's own
  SSH forwarder, so the QEMU guest SSH is forwarded on host port **2223**
  (`QNX_SSH_PORT=2223`). The code default stays 2222.

## Run the bridge (mock target — works now)

```sh
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python -m qnx_agent_bridge        # MCP server on stdio
```

Test it (no QNX install needed):

```sh
python tests/test_tools.py        # parser + tool + service tests, mock target
PYTHONPATH=src .venv/bin/python tests/test_mcp_client.py   # MCP probe, mock
```

## Run against a real QNX target

Boot the QEMU guest first (see `qnx/README.md`), then:

```sh
QNX_TARGET=ssh QNX_SSH_HOST=127.0.0.1 QNX_SSH_PORT=2223 \
  python -m qnx_agent_bridge
```

(Port 2223 on the NexNodo build box; the code default is 2222.)

Live probe against the real target:

```sh
QNX_TARGET=ssh QNX_SSH_HOST=127.0.0.1 QNX_SSH_PORT=2223 \
  PYTHONPATH=src .venv/bin/python tests/test_mcp_client.py
```

## Build Hello World + the heartbeat service for QNX

```sh
source ~/qnx800/qnxsdp-env.sh
cd qnx && ./build.sh             # hello.c
./build-heartbeat.sh             # heartbeat.c → /data/qnx-heartbeat on the target
```

See `qnx/README.md`.

## Roadmap

- **Phase 1 (5 Dec):** setup + skeleton — this repo.
- **Phase 2 (5 Dec):** SDP install, QEMU boot image, Hello World
  verified on QNX, `SSHQNXTarget` verified live — DONE.
- **Phase 3 (6 Dec):** control tools (`qnx_service_control`), heartbeat
  demo service, live verification — DONE.
- **Phase 4 (6 Dec):** end-to-end test + demo video (≤3 min) — DONE. Demo video (2:36, public): https://youtu.be/21-_xBEwu1M
- **Phase 5 (15 Dec):** submit to Devpost before 16 Dec 02:00 Bangkok.

## License

MIT — see `LICENSE`.
