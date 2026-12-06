"""QNX target abstraction.

A QNXTarget is anything the bridge can ask about a QNX 8.0 system:
a live target reached over SSH, or a mock used for development and tests.

Two implementations ship:

* MockQNXTarget — in-process fake whose data is modelled on real QNX
  ``pidin`` / ``showmem`` output shapes. Used for development and for
  testing the MCP layer without a live QNX target.
* SSHQNXTarget — runs ``pidin`` / ``pidin info`` / ``showmem`` on a real
  QNX target over SSH and parses the output. Verified against the live
  QNX 8.0 QEMU guest in Phase 2 (see README.md).

Phase 3 adds service control: ``service_control(action, service)`` can
start, stop, restart and check a service on the target. QNX has no
systemd — a "service" here is a long-running process the bridge starts
detached (``on -d``) and stops (``slay``). Only services in
``CONTROLLABLE_SERVICES`` may be controlled; system services (procnto,
sshd, drivers, slogger2) are refused, because stopping them would kill
the target or the bridge's own SSH path.
"""

from __future__ import annotations

import re
import subprocess
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Optional


@dataclass
class ProcessInfo:
    pid: int
    name: str
    state: str = "UNKNOWN"
    priority: str = ""
    memory_kb: int = 0

    def to_dict(self) -> dict:
        return {
            "pid": self.pid,
            "name": self.name,
            "state": self.state,
            "priority": self.priority,
            "memory_kb": self.memory_kb,
        }


@dataclass
class SystemResources:
    total_ram_kb: int
    free_ram_kb: int
    cpu_count: int = 1
    uptime_seconds: int = 0

    @property
    def used_ram_kb(self) -> int:
        return max(0, self.total_ram_kb - self.free_ram_kb)

    @property
    def ram_used_percent(self) -> float:
        if self.total_ram_kb <= 0:
            return 0.0
        return round(100.0 * self.used_ram_kb / self.total_ram_kb, 1)

    def to_dict(self) -> dict:
        return {
            "total_ram_kb": self.total_ram_kb,
            "free_ram_kb": self.free_ram_kb,
            "used_ram_kb": self.used_ram_kb,
            "ram_used_percent": self.ram_used_percent,
            "cpu_count": self.cpu_count,
            "uptime_seconds": self.uptime_seconds,
        }


@dataclass
class SystemInfo:
    hostname: str
    os_name: str = "QNX"
    os_version: str = "8.0.0"
    arch: str = "x86_64"
    uptime_seconds: int = 0

    def to_dict(self) -> dict:
        return {
            "hostname": self.hostname,
            "os_name": self.os_name,
            "os_version": self.os_version,
            "arch": self.arch,
            "uptime_seconds": self.uptime_seconds,
        }


@dataclass
class ServiceStatus:
    """State of a controllable service after a control action."""

    name: str
    state: str  # "running" | "stopped"
    pid: Optional[int] = None
    note: str = ""

    def to_dict(self) -> dict:
        return {
            "service": self.name,
            "state": self.state,
            "pid": self.pid,
            "note": self.note,
        }


# Services the bridge is allowed to control. Keys are the service name
# (matched against the basename of the process name in pidin output).
# "start_cmd" is run detached on the target (QNX `on -d`); stopping uses
# `slay <name>`. Anything not listed here is refused by service_control.
CONTROLLABLE_SERVICES = {
    "qnx-heartbeat": {
        "start_cmd": "/data/qnx-heartbeat",
        "description": (
            "Demo service: appends a heartbeat line to "
            "/data/heartbeat.log every 5 seconds. "
            "Built from qnx/heartbeat.c, deployed at /data/qnx-heartbeat."
        ),
    },
}


class QNXTarget(ABC):
    """Anything that can answer questions about a QNX system."""

    name: str = "qnx-target"

    @abstractmethod
    def list_processes(self) -> list[ProcessInfo]:
        ...

    @abstractmethod
    def system_resources(self) -> SystemResources:
        ...

    @abstractmethod
    def system_info(self) -> SystemInfo:
        ...

    @abstractmethod
    def service_control(self, action: str, service: str) -> ServiceStatus:
        """Start, stop, restart or check a service.

        action: "start" | "stop" | "restart" | "status".
        Raises ValueError for an unknown action or a service that is not
        in CONTROLLABLE_SERVICES, RuntimeError if the action fails on
        the target. start/stop are idempotent.
        """
        ...


def _check_service_args(action: str, service: str) -> str:
    """Validate a service_control call; returns the normalized action."""
    action = action.lower()
    if action not in ("start", "stop", "restart", "status"):
        raise ValueError(
            f"unknown action {action!r} (want start|stop|restart|status)"
        )
    if service not in CONTROLLABLE_SERVICES:
        raise ValueError(
            f"service {service!r} is not controllable through this bridge; "
            f"controllable services: {', '.join(sorted(CONTROLLABLE_SERVICES))}. "
            "System services (procnto, sshd, drivers, slogger2) are never "
            "controllable — stopping them would kill the target or the "
            "bridge's own connection."
        )
    return action


# ---------------------------------------------------------------------------
# Parsers for real QNX command output.
# These are pure functions, unit-tested in tests/test_tools.py against sample
# text in the documented QNX formats, and validated against the live target
# in Phase 2 (QNX SDP 8.0 + QEMU).
# ---------------------------------------------------------------------------

_PIDIN_LINE = re.compile(
    r"^\s*(\d+)\s+\d+\s+(\S+)\s+(\S+)\s+(\S+)", re.MULTILINE
)


def parse_pidin(text: str) -> list[ProcessInfo]:
    """Parse ``pidin`` output.

    Columns: pid, tid, name, prio, STATE, Blocked. One row per thread, so
    the same pid appears several times — we keep the first row per pid.
    Names may carry a path prefix (e.g. ``/proc/boot/procnto-smp-instr``
    or ``data/qnx-heartbeat``); callers match on the basename.
    """
    seen: dict[int, ProcessInfo] = {}
    for m in _PIDIN_LINE.finditer(text):
        pid = int(m.group(1))
        if pid in seen:
            continue
        seen[pid] = ProcessInfo(
            pid=pid,
            name=m.group(2),
            priority=m.group(3),
            state=m.group(4),
        )
    return sorted(seen.values(), key=lambda p: p.pid)


def parse_pidin_info(text: str) -> dict:
    """Parse ``pidin info`` output (tolerant regexes, field order may vary)."""
    out: dict = {}
    m = re.search(r"CPU:(\S+)", text)
    if m:
        out["arch"] = m.group(1)
    m = re.search(r"Release:(\S+)", text)
    if m:
        out["os_version"] = m.group(1)
    m = re.search(r"FreeMem:(\d+)[Mm][Bb]/(\d+)[Mm][Bb]", text)
    if m:
        out["free_ram_kb"] = int(m.group(1)) * 1024
        out["total_ram_kb"] = int(m.group(2)) * 1024
    m = re.search(r"BootTime:(.*)", text)
    if m:
        out["boot_time"] = m.group(1).strip()
    return out


def parse_showmem(text: str) -> dict:
    """Parse ``showmem`` output (tolerant regexes)."""
    out: dict = {}
    m = re.search(r"(\d+)\s*M(?:B)?\s+total", text, re.IGNORECASE)
    if m:
        out["total_ram_kb"] = int(m.group(1)) * 1024
    m = re.search(r"(\d+)\s*M(?:B)?\s+free", text, re.IGNORECASE)
    if m:
        out["free_ram_kb"] = int(m.group(1)) * 1024
    return out


# ---------------------------------------------------------------------------
# Mock target — development / tests. Data modelled on real QNX pidin output
# shapes (a minimal QNX 8.0 QEMU guest: procnto + drivers + shell).
# ---------------------------------------------------------------------------

_MOCK_PROCESSES = [
    (1, "procnto-smp", "READY", "0f"),
    (2, "pci-bios", "RECEIVE", "10o"),
    (3, "devb-eide", "RECEIVE", "10o"),
    (4, "devc-ser8250", "RECEIVE", "10o"),
    (5, "devc-con-hid", "RECEIVE", "10o"),
    (6, "io-pkt-v6-hc", "RECEIVE", "10o"),
    (7, "sshd", "RECEIVE", "10o"),
    (8, "mqueue", "RECEIVE", "10o"),
    (9, "slogger2", "RECEIVE", "10o"),
    (10, "sh", "REPLY", "10o"),
]


class MockQNXTarget(QNXTarget):
    """In-process fake QNX 8.0 target. No QNX install needed."""

    name = "mock-qnx-8.0-qemu"

    def __init__(self) -> None:
        self._services: dict[str, ServiceStatus] = {
            svc: ServiceStatus(name=svc, state="stopped")
            for svc in CONTROLLABLE_SERVICES
        }

    def list_processes(self) -> list[ProcessInfo]:
        procs = [
            ProcessInfo(pid=pid, name=name, state=state, priority=prio,
                        memory_kb=256 + pid * 16)
            for pid, name, state, prio in _MOCK_PROCESSES
        ]
        # A running mock service shows up in the process list, like the
        # real one does in pidin.
        for svc, st in self._services.items():
            if st.state == "running":
                procs.append(ProcessInfo(
                    pid=st.pid or 4242, name=svc, state="NANOSLEEP",
                    priority="10r", memory_kb=512))
        return sorted(procs, key=lambda p: p.pid)

    def system_resources(self) -> SystemResources:
        return SystemResources(
            total_ram_kb=512 * 1024,
            free_ram_kb=312 * 1024,
            cpu_count=2,
            uptime_seconds=3600,
        )

    def system_info(self) -> SystemInfo:
        return SystemInfo(
            hostname="qnx-qemu",
            os_name="QNX",
            os_version="8.0.0",
            arch="x86_64",
            uptime_seconds=3600,
        )

    def service_control(self, action: str, service: str) -> ServiceStatus:
        action = _check_service_args(action, service)
        st = self._services[service]
        if action == "status":
            return st
        if action == "stop" or action == "restart":
            if st.state == "stopped":
                if action == "stop":
                    return ServiceStatus(name=service, state="stopped",
                                         note="already stopped")
            else:
                st = ServiceStatus(name=service, state="stopped")
                self._services[service] = st
                if action == "stop":
                    return st
        # start (or restart after the stop above)
        if st.state == "running":
            return ServiceStatus(name=service, state="running", pid=st.pid,
                                 note="already running")
        st = ServiceStatus(name=service, state="running", pid=4242)
        self._services[service] = st
        return st


# ---------------------------------------------------------------------------
# SSH target — real QNX 8.0 over SSH (QEMU guest with sshd, localhost:2222).
# Verified against the live target in Phase 2.
# ---------------------------------------------------------------------------

class SSHQNXTarget(QNXTarget):
    """QNX 8.0 target reached over SSH. Runs pidin/showmem on the target."""

    def __init__(self, host: str = "127.0.0.1", port: int = 2222,
                 user: str = "root", timeout: int = 10):
        self.host = host
        self.port = port
        self.user = user
        self.timeout = timeout
        self.name = f"ssh-qnx@{host}:{port}"

    def _run(self, command: str) -> str:
        result = subprocess.run(
            ["ssh", "-p", str(self.port),
             "-o", "BatchMode=yes",
             "-o", "StrictHostKeyChecking=no",
             "-o", f"ConnectTimeout={self.timeout}",
             f"{self.user}@{self.host}", command],
            capture_output=True, text=True, timeout=self.timeout + 5,
        )
        if result.returncode != 0:
            raise RuntimeError(
                f"QNX command {command!r} failed on {self.name}: "
                f"{result.stderr.strip()}"
            )
        return result.stdout

    def list_processes(self) -> list[ProcessInfo]:
        return parse_pidin(self._run("pidin"))

    def system_resources(self) -> SystemResources:
        # showmem is not in the default mkqnximage QEMU image; fall back
        # to pidin info (which always reports FreeMem/TotalMem) when it
        # is missing.
        try:
            mem = parse_showmem(self._run("showmem"))
        except RuntimeError:
            mem = {}
        info = parse_pidin_info(self._run("pidin info"))
        total = mem.get("total_ram_kb") or info.get("total_ram_kb") or 0
        free = mem.get("free_ram_kb") or info.get("free_ram_kb") or 0
        return SystemResources(
            total_ram_kb=total,
            free_ram_kb=free,
            cpu_count=1,
            uptime_seconds=0,
        )

    def system_info(self) -> SystemInfo:
        info = parse_pidin_info(self._run("pidin info"))
        hostname = self._run("hostname").strip() or "qnx-target"
        return SystemInfo(
            hostname=hostname,
            os_name="QNX",
            os_version=info.get("os_version", "8.0.0"),
            arch=info.get("arch", "x86_64"),
            uptime_seconds=0,
        )

    def _find_service_pid(self, service: str) -> Optional[int]:
        """PID of a running service, matched on the process basename."""
        for proc in parse_pidin(self._run("pidin")):
            if proc.name.split("/")[-1] == service:
                return proc.pid
        return None

    def _slay(self, service: str) -> None:
        """Kill a service by name.

        QNX slay's exit code is not a success signal in this image:
        it exits 1 when it kills a process and 0 when it finds
        nothing — so the exit code is ignored here. Whether the
        process is actually gone is checked with pidin afterwards.
        """
        subprocess.run(
            ["ssh", "-p", str(self.port),
             "-o", "BatchMode=yes",
             "-o", "StrictHostKeyChecking=no",
             "-o", f"ConnectTimeout={self.timeout}",
             f"{self.user}@{self.host}", f"slay {service}"],
            capture_output=True, text=True, timeout=self.timeout + 5,
        )

    def service_control(self, action: str, service: str) -> ServiceStatus:
        action = _check_service_args(action, service)
        spec = CONTROLLABLE_SERVICES[service]

        if action == "status":
            pid = self._find_service_pid(service)
            return ServiceStatus(
                name=service,
                state="running" if pid is not None else "stopped",
                pid=pid,
            )

        if action == "stop" or action == "restart":
            pid = self._find_service_pid(service)
            if pid is None:
                if action == "stop":
                    return ServiceStatus(name=service, state="stopped",
                                         note="already stopped")
            else:
                self._slay(service)
                if self._find_service_pid(service) is not None:
                    raise RuntimeError(
                        f"slay {service} did not stop pid {pid}"
                    )
                if action == "stop":
                    return ServiceStatus(name=service, state="stopped")

        # start (or restart after the stop above)
        pid = self._find_service_pid(service)
        if pid is not None:
            return ServiceStatus(name=service, state="running", pid=pid,
                                 note="already running")
        # Detach stdio: a daemon started over SSH inherits the session's
        # pipes, and ssh waits for them — without the redirect the call
        # hangs until the daemon is killed.
        self._run(f"on -d {spec['start_cmd']} </dev/null >/dev/null 2>&1")
        pid = None
        for _ in range(5):
            time.sleep(1)
            pid = self._find_service_pid(service)
            if pid is not None:
                break
        if pid is None:
            raise RuntimeError(
                f"{service} did not appear in pidin after start"
            )
        return ServiceStatus(name=service, state="running", pid=pid)
