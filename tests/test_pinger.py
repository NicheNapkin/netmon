import subprocess

import pytest

from netmon import pinger
from netmon.pinger import build_ping_command, parse_response_time


@pytest.mark.parametrize("output, expected", [
    ("Reply from 8.8.8.8: bytes=32 time=14ms TTL=117", 14.0),                    # Windows
    ("Reply from 192.168.1.1: bytes=32 time<1ms TTL=64", 1.0),                    # Windows, very fast
    ("64 bytes from 1.1.1.1: icmp_seq=1 ttl=57 time=9.81 ms", 9.81),              # Linux
    ("64 bytes from 1.1.1.1: icmp_seq=0 ttl=57 time=12.345 ms", 12.345),          # macOS
    ("Request timed out.", None),
])
def test_parse_response_time(output, expected):
    assert parse_response_time(output) == expected


def test_ping_command_per_os():
    assert build_ping_command("h", 2, "Windows") == ["ping", "-n", "1", "-w", "2000", "h"]
    assert build_ping_command("h", 2, "Darwin") == ["ping", "-c", "1", "-W", "2000", "h"]
    assert build_ping_command("h", 2, "Linux") == ["ping", "-c", "1", "-W", "2", "h"]
    assert build_ping_command("h", 0.3, "Linux")[-2] == "1"  # Linux needs at least 1 second


def fake_run(returncode, stdout):
    """Replace subprocess.run so tests never touch the real network."""
    def run(*args, **kwargs):
        return subprocess.CompletedProcess(args, returncode, stdout=stdout, stderr="")
    return run


def test_ping_success(monkeypatch):
    monkeypatch.setattr(pinger.subprocess, "run",
                        fake_run(0, "64 bytes from 10.0.0.1: icmp_seq=1 ttl=64 time=3.2 ms"))
    r = pinger.ping("10.0.0.1")
    assert r.reachable and r.response_ms == 3.2


def test_ping_failure(monkeypatch):
    monkeypatch.setattr(pinger.subprocess, "run", fake_run(1, "Request timed out."))
    r = pinger.ping("10.0.0.1")
    assert not r.reachable and r.response_ms is None
    assert "timed out" in r.error


def test_windows_unreachable_with_exit_code_zero_is_down(monkeypatch):
    out = "Reply from 192.168.1.5: Destination host unreachable."
    monkeypatch.setattr(pinger.subprocess, "run", fake_run(0, out))
    assert not pinger.ping("192.168.1.99").reachable


def test_ping_command_timeout(monkeypatch):
    def run(*a, **k):
        raise subprocess.TimeoutExpired("ping", 5)
    monkeypatch.setattr(pinger.subprocess, "run", run)
    assert not pinger.ping("10.0.0.1").reachable


def test_ping_many_returns_every_host(monkeypatch):
    monkeypatch.setattr(pinger.subprocess, "run", fake_run(0, "ttl=64 time=1 ms"))
    results = pinger.ping_many(["a", "b", "c"])
    assert set(results) == {"a", "b", "c"}
    assert pinger.ping_many([]) == {}
