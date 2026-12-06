"""Tests for QNX Agent Bridge (Phases 1–3).

Run on the build box:  python -m pytest tests/ -v
or without pytest:    python tests/test_tools.py

Three layers:
1. Parser tests — the pidin / pidin info / showmem parsers against sample
   text in the documented QNX formats. These samples are modelled on the
   documented formats (not captured from a live system); they were
   validated against a live QNX 8.0 target in Phase 2.
2. MCP tool tests — the tools against MockQNXTarget, asserting the shape
   of the data an AI agent receives.
3. Service control tests (Phase 3) — start/stop/restart/status against
   the mock target, plus refusal of protected/unknown services.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from qnx_agent_bridge.server import (
    get_target,
    qnx_list_processes,
    qnx_service_control,
    qnx_system_info,
    qnx_system_resources,
)
from qnx_agent_bridge.target import (
    MockQNXTarget,
    parse_pidin,
    parse_pidin_info,
    parse_showmem,
)

# Sample pidin output, documented QNX format (pid tid name prio STATE).
SAMPLE_PIDIN = """\
           pid tid name               prio STATE       Blocked
              1   1 procnto-smp         0f READY
              1   2 procnto-smp        10r RUNNING
              1   3 procnto-smp        10r READY
           4098   1 devc-con-hid        10o RECEIVE      1
          12292   1 mqueue              10o RECEIVE      1
          16386   1 sshd                10o RECEIVE      1
"""

# Sample pidin info output, documented QNX format.
SAMPLE_PIDIN_INFO = (
    "CPU:X86_64 Release:8.0.0  FreeMem:1983Mb/4096Mb "
    "BootTime:Dec 05 06:00:00 2026\n"
)

# Sample showmem output, documented QNX format.
SAMPLE_SHOWMEM = "System RAM:  4096M total,  1983M free\n"


def test_parse_pidin_dedupes_threads():
    procs = parse_pidin(SAMPLE_PIDIN)
    # pid 1 appears 3 times (3 threads) but is one process.
    assert [p.pid for p in procs] == [1, 4098, 12292, 16386]
    assert procs[0].name == "procnto-smp"
    assert procs[0].state == "READY"
    assert procs[3].name == "sshd"


def test_parse_pidin_info():
    info = parse_pidin_info(SAMPLE_PIDIN_INFO)
    assert info["arch"] == "X86_64"
    assert info["os_version"] == "8.0.0"
    assert info["total_ram_kb"] == 4096 * 1024
    assert info["free_ram_kb"] == 1983 * 1024


def test_parse_showmem():
    mem = parse_showmem(SAMPLE_SHOWMEM)
    assert mem["total_ram_kb"] == 4096 * 1024
    assert mem["free_ram_kb"] == 1983 * 1024


def test_tools_against_mock():
    target = get_target()
    assert isinstance(target, MockQNXTarget)

    procs = qnx_list_processes()
    assert procs["count"] == 10
    assert procs["processes"][0]["name"] == "procnto-smp"
    assert all("pid" in p and "state" in p for p in procs["processes"])

    res = qnx_system_resources()
    assert res["total_ram_kb"] == 512 * 1024
    assert res["free_ram_kb"] == 312 * 1024
    assert res["ram_used_percent"] == 39.1
    assert res["cpu_count"] == 2

    info = qnx_system_info()
    assert info["os_name"] == "QNX"
    assert info["os_version"] == "8.0.0"
    assert info["arch"] == "x86_64"


def test_service_control_mock():
    target = MockQNXTarget()

    st = target.service_control("status", "qnx-heartbeat")
    assert st.state == "stopped" and st.pid is None

    st = target.service_control("start", "qnx-heartbeat")
    assert st.state == "running" and st.pid is not None

    # Idempotent: starting a running service just reports it.
    st = target.service_control("start", "qnx-heartbeat")
    assert st.state == "running" and st.note == "already running"

    # A running service shows up in the process list.
    names = [p.name for p in target.list_processes()]
    assert "qnx-heartbeat" in names

    st = target.service_control("restart", "qnx-heartbeat")
    assert st.state == "running" and st.pid is not None

    st = target.service_control("stop", "qnx-heartbeat")
    assert st.state == "stopped" and st.pid is None

    # Idempotent: stopping a stopped service just reports it.
    st = target.service_control("stop", "qnx-heartbeat")
    assert st.state == "stopped" and st.note == "already stopped"

    names = [p.name for p in target.list_processes()]
    assert "qnx-heartbeat" not in names


def test_service_control_refuses_protected_and_unknown():
    target = MockQNXTarget()
    # System services must never be controllable — stopping sshd would
    # kill the bridge's own connection; stopping procnto kills QNX.
    for bad in ("sshd", "procnto-smp", "slogger2", "pci-server",
                "devc-ser8250", "no-such-service"):
        try:
            target.service_control("stop", bad)
        except ValueError:
            pass
        else:
            raise AssertionError(f"{bad} was not refused")
    try:
        target.service_control("explode", "qnx-heartbeat")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown action was not refused")


def test_service_control_tool_against_mock():
    # The MCP tool itself, against the cached mock target.
    res = qnx_service_control(action="status", service="qnx-heartbeat")
    assert res["service"] == "qnx-heartbeat"
    assert res["state"] in ("running", "stopped")
    res = qnx_service_control(action="start", service="qnx-heartbeat")
    assert res["state"] == "running" and res["pid"] is not None
    res = qnx_service_control(action="stop", service="qnx-heartbeat")
    assert res["state"] == "stopped" and res["pid"] is None


if __name__ == "__main__":
    test_parse_pidin_dedupes_threads()
    test_parse_pidin_info()
    test_parse_showmem()
    test_tools_against_mock()
    test_service_control_mock()
    test_service_control_refuses_protected_and_unknown()
    test_service_control_tool_against_mock()
    print("All Phase 1–3 tests passed.")
