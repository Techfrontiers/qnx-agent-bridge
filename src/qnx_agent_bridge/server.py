"""MCP server for QNX Agent Bridge.

Exposes a live QNX 8.0 system to AI agents through the Model Context
Protocol (MCP). An agent asks in plain language; the bridge answers with
live data from the target — and, since Phase 3, can also control services
on it.

Tools:
  * qnx_list_processes   — processes running on the QNX target
  * qnx_system_resources — RAM / CPU usage of the QNX target
  * qnx_system_info      — QNX system identification (hostname, OS, arch)
  * qnx_service_control  — start/stop/restart/status a service (Phase 3)

Target selection (env):
  QNX_TARGET=mock   (default) in-process fake QNX 8.0 target — no QNX
                    install needed, for development and tests.
  QNX_TARGET=ssh    real QNX 8.0 target over SSH (QEMU guest with sshd).
                    QNX_SSH_HOST (default 127.0.0.1),
                    QNX_SSH_PORT (default 2222),
                    QNX_SSH_USER (default root).

Run:  python -m qnx_agent_bridge   (or: qnx-agent-bridge, after pip install)
Transport: stdio (standard for MCP servers).
"""

from __future__ import annotations

import os

from mcp.server.mcpserver import MCPServer

from .target import MockQNXTarget, QNXTarget, SSHQNXTarget

mcp = MCPServer("qnx-agent-bridge")

_target: QNXTarget | None = None


def get_target() -> QNXTarget:
    """Lazily build the configured target (cached)."""
    global _target
    if _target is None:
        kind = os.environ.get("QNX_TARGET", "mock").lower()
        if kind == "ssh":
            _target = SSHQNXTarget(
                host=os.environ.get("QNX_SSH_HOST", "127.0.0.1"),
                port=int(os.environ.get("QNX_SSH_PORT", "2222")),
                user=os.environ.get("QNX_SSH_USER", "root"),
            )
        else:
            _target = MockQNXTarget()
    return _target


@mcp.tool()
def qnx_list_processes() -> dict:
    """List the processes running on the QNX 8.0 target.

    Returns each process with pid, name, state (READY/RUNNING/RECEIVE/...),
    priority and memory usage in KB.
    """
    target = get_target()
    procs = target.list_processes()
    return {
        "target": target.name,
        "count": len(procs),
        "processes": [p.to_dict() for p in procs],
    }


@mcp.tool()
def qnx_system_resources() -> dict:
    """Report RAM and CPU usage of the QNX target.

    Returns total/free/used RAM in KB, RAM used as a percentage, CPU count
    and uptime in seconds.
    """
    target = get_target()
    res = target.system_resources()
    return {"target": target.name, **res.to_dict()}


@mcp.tool()
def qnx_system_info() -> dict:
    """Report QNX system identification: hostname, OS name/version, arch.

    Use this first to confirm which target the bridge is talking to.
    """
    target = get_target()
    info = target.system_info()
    return {"target": target.name, **info.to_dict()}


@mcp.tool()
def qnx_service_control(action: str, service: str) -> dict:
    """Start, stop, restart or check a service on the QNX 8.0 target.

    action: "start", "stop", "restart" or "status".
    service: which service to control. Only services the bridge is
    allowed to control work — currently "qnx-heartbeat", a demo service
    that logs a heartbeat line every 5 seconds. System services
    (procnto, sshd, drivers, slogger2) are refused: stopping them would
    kill the target or the bridge's own connection. start/stop are
    idempotent: starting a running service (or stopping a stopped one)
    just reports its current state.
    """
    target = get_target()
    st = target.service_control(action, service)
    return {"target": target.name, **st.to_dict()}


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
