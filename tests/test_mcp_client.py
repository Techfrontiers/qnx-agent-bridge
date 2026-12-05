"""Production-shaped MCP probe (Phase 1).

Spawns the real server as a subprocess over stdio, does a real MCP
handshake (initialize), lists the tools, and calls all three tools
against the mock target. This is the same path an AI agent uses — not a
direct function call.

Run on the build box:  PYTHONPATH=src .venv/bin/python tests/test_mcp_client.py
"""

import asyncio
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO_ROOT = os.path.join(os.path.dirname(__file__), "..")


async def main() -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.path.join(REPO_ROOT, "src")
    # Target honours QNX_TARGET from the environment (default mock).
    # For a live-target probe: QNX_TARGET=ssh QNX_SSH_PORT=2223 ...
    env["QNX_TARGET"] = os.environ.get("QNX_TARGET", "mock")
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
            assert names == [
                "qnx_list_processes",
                "qnx_system_info",
                "qnx_system_resources",
            ], f"unexpected tools: {names}"
            print(f"Tools listed: {names}")

            for tool_name in names:
                result = await session.call_tool(tool_name, {})
                assert result.content, f"{tool_name} returned no content"
                payload = json.loads(result.content[0].text)
                print(f"{tool_name}: {json.dumps(payload)[:200]}...")

            # Spot-check the numbers an agent would see.
            # Mock target: exact values. Live target (QNX_TARGET=ssh):
            # structural checks against real data (RAM/process counts
            # differ per target).
            res = await session.call_tool("qnx_system_resources", {})
            data = json.loads(res.content[0].text)
            procs = await session.call_tool("qnx_list_processes", {})
            pdata = json.loads(procs.content[0].text)
            if env["QNX_TARGET"] == "ssh":
                assert data["total_ram_kb"] > 0, data
                assert 0.0 <= data["ram_used_percent"] <= 100.0, data
                assert pdata["count"] > 0, pdata
                assert "procnto" in pdata["processes"][0]["name"], pdata
                print(f"LIVE target checks passed: "
                      f"{data['total_ram_kb']} KB total, "
                      f"{pdata['count']} processes.")
            else:
                assert data["total_ram_kb"] == 512 * 1024
                assert data["ram_used_percent"] == 39.1
                assert pdata["count"] == 10
                assert pdata["processes"][0]["name"] == "procnto-smp"

    print("MCP client probe passed: handshake + 3 tools over stdio.")


if __name__ == "__main__":
    asyncio.run(main())
