"""Production-shaped MCP probe (Phases 1–3).

Spawns the real server as a subprocess over stdio, does a real MCP
handshake (initialize), lists the tools, and calls all four tools.
This is the same path an AI agent uses — not a direct function call.

Run on the build box:  PYTHONPATH=src .venv/bin/python tests/test_mcp_client.py
For a live-target probe: QNX_TARGET=ssh QNX_SSH_PORT=2223 ...
"""

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")

READ_TOOLS = [
    "qnx_list_processes",
    "qnx_system_info",
    "qnx_system_resources",
]
ALL_TOOLS = sorted(READ_TOOLS + ["qnx_service_control"])


async def call(session, name, args=None):
    result = await session.call_tool(name, args or {})
    assert result.content, f"{name} returned no content"
    if getattr(result, "is_error", False):
        raise AssertionError(
            f"{name} {args or {}} returned an error: "
            f"{result.content[0].text}"
        )
    return json.loads(result.content[0].text)


async def main() -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.path.join(REPO_ROOT, "src")
    # Target honours QNX_TARGET from the environment (default mock).
    # For a live-target probe: QNX_TARGET=ssh QNX_SSH_PORT=2223 ...
    env["QNX_TARGET"] = os.environ.get("QNX_TARGET", "mock")
    live = env["QNX_TARGET"] == "ssh"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "qnx_agent_bridge"],
        env=env,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            names = sorted(t.name for t in tools.tools)
            assert names == ALL_TOOLS, f"unexpected tools: {names}"
            print(f"Tools listed: {names}")

            for tool_name in READ_TOOLS:
                payload = await call(session, tool_name)
                print(f"{tool_name}: {json.dumps(payload)[:200]}...")

            # Spot-check the numbers an agent would see.
            res = await call(session, "qnx_system_resources")
            procs = await call(session, "qnx_list_processes")
            if live:
                assert res["total_ram_kb"] > 0, res
                assert 0.0 <= res["ram_used_percent"] <= 100.0, res
                assert procs["count"] > 0, procs
                assert "procnto" in procs["processes"][0]["name"], procs
                print(f"LIVE target checks passed: "
                      f"{res['total_ram_kb']} KB total, "
                      f"{procs['count']} processes.")
            else:
                assert res["total_ram_kb"] == 512 * 1024
                assert res["ram_used_percent"] == 39.1
                assert procs["count"] == 10
                assert procs["processes"][0]["name"] == "procnto-smp"

            # --- Phase 3: service control, same flow on mock and live ---
            svc = {"service": "qnx-heartbeat"}
            st = await call(session, "qnx_service_control",
                            {"action": "status", **svc})
            print(f"qnx_service_control status: {json.dumps(st)}")
            assert st["state"] in ("running", "stopped")

            st = await call(session, "qnx_service_control",
                            {"action": "start", **svc})
            print(f"qnx_service_control start: {json.dumps(st)}")
            assert st["state"] == "running" and st["pid"], st

            procs = await call(session, "qnx_list_processes")
            found = [p for p in procs["processes"]
                     if p["name"].split("/")[-1] == "qnx-heartbeat"]
            assert len(found) == 1 and found[0]["pid"] == st["pid"], procs
            print(f"heartbeat visible in pidin: pid {found[0]['pid']}")

            st = await call(session, "qnx_service_control",
                            {"action": "status", **svc})
            assert st["state"] == "running" and st["pid"], st

            st = await call(session, "qnx_service_control",
                            {"action": "stop", **svc})
            print(f"qnx_service_control stop: {json.dumps(st)}")
            assert st["state"] == "stopped" and st["pid"] is None, st

            procs = await call(session, "qnx_list_processes")
            found = [p for p in procs["processes"]
                     if p["name"].split("/")[-1] == "qnx-heartbeat"]
            assert not found, procs
            print("heartbeat gone from pidin after stop")

            # Protected services must be refused over MCP too.
            err = await session.call_tool(
                "qnx_service_control", {"action": "stop", "service": "sshd"})
            assert err.is_error, "stopping sshd was not refused"
            print("refusal check passed: stopping sshd is an error")

    print("MCP client probe passed: handshake + 4 tools over stdio.")


if __name__ == "__main__":
    asyncio.run(main())
