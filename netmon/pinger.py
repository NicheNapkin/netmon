"""Ping a host using the operating system's own `ping` command.
"""
from __future__ import annotations

import platform
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

# Matches "time=12.3 ms", "time=12ms", "time<1ms" (Windows), "TIME=4 MS"
_TIME_RE = re.compile(r"time\s*[=<]\s*([\d.]+)\s*ms", re.IGNORECASE)


@dataclass
class PingResult:
    host: str
    reachable: bool
    response_ms: float | None  # None when the host did not answer
    error: str | None = None


def build_ping_command(host: str, timeout_s: float, system: str | None = None) -> list[str]:
    """Return the ping command for this OS: one packet, with a timeout.

    Each OS spells the flags differently, which is the main cross-platform trap:
    Windows: -n count, -w timeout in milliseconds
    macOS:   -c count, -W timeout in milliseconds
    Linux:   -c count, -W timeout in whole seconds
    """
    system = (system or platform.system()).lower()
    if system == "windows":
        return ["ping", "-n", "1", "-w", str(int(timeout_s * 1000)), host]
    if system == "darwin":
        return ["ping", "-c", "1", "-W", str(int(timeout_s * 1000)), host]
    return ["ping", "-c", "1", "-W", str(max(1, round(timeout_s))), host]


def parse_response_time(output: str) -> float | None:
    """Pull the round-trip time in ms out of ping's text output."""
    match = _TIME_RE.search(output)
    return float(match.group(1)) if match else None


def ping(host: str, timeout_s: float = 2.0) -> PingResult:
    cmd = build_ping_command(host, timeout_s)
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            # Safety net in case ping itself hangs (e.g. slow DNS lookup)
            timeout=timeout_s + 3,
        )
    except subprocess.TimeoutExpired:
        return PingResult(host, False, None, "ping command timed out")
    except FileNotFoundError:
        return PingResult(host, False, None, "ping command not found on this system")
    elapsed_ms = (time.perf_counter() - started) * 1000

    output = proc.stdout + proc.stderr
    # Windows quirk: "Destination host unreachable" replies come from a router
    # and can still exit with code 0. A real echo reply always contains "TTL=".
    reachable = proc.returncode == 0 and "ttl=" in output.lower()
    if not reachable:
        return PingResult(host, False, None, _short_error(output))

    rtt = parse_response_time(output)
    # Fallback: non-English ping output may not say "time=". Use wall-clock time,
    # which overestimates a little because it includes starting the process.
    return PingResult(host, True, rtt if rtt is not None else round(elapsed_ms, 1))


def ping_many(hosts: list[str], timeout_s: float = 2.0) -> dict[str, PingResult]:
    """Ping all hosts at the same time, so 20 dead hosts don't take 20 x timeout."""
    if not hosts:
        return {}
    with ThreadPoolExecutor(max_workers=min(32, len(hosts))) as pool:
        results = pool.map(lambda h: ping(h, timeout_s), hosts)
    return {r.host: r for r in results}


def _short_error(output: str) -> str:
    lines = [ln.strip() for ln in output.splitlines() if ln.strip()]
    for ln in lines:
        low = ln.lower()
        if any(k in low for k in ("unreachable", "timed out", "unknown host", "could not find", "name or service")):
            return ln
    return "no reply"
