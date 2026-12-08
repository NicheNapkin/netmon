"""Load and validate the YAML config file into plain Python objects."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Device:
    name: str
    host: str


@dataclass
class EmailConfig:
    enabled: bool = False
    smtp_host: str = "localhost"
    smtp_port: int = 587
    use_tls: bool = True
    username: str = ""
    password: str = ""
    from_addr: str = ""
    to_addrs: list[str] = field(default_factory=list)


@dataclass
class Config:
    devices: list[Device]
    interval_seconds: float = 10
    timeout_seconds: float = 2
    failure_threshold: int = 2
    database: str = "netmon.db"
    desktop_alerts: bool = True
    email: EmailConfig = field(default_factory=EmailConfig)


def load_config(path: str | Path) -> Config:
    raw = yaml.safe_load(Path(path).read_text()) or {}

    devices = [Device(name=d.get("name", d["host"]), host=d["host"]) for d in raw.get("devices", [])]
    if not devices:
        raise ValueError("config has no devices to monitor")

    alerts = raw.get("alerts", {}) or {}
    email = EmailConfig(**(alerts.get("email") or {}))
    # Secrets are better kept out of files: an environment variable wins.
    email.password = os.environ.get("NETMON_SMTP_PASSWORD", email.password)

    cfg = Config(
        devices=devices,
        interval_seconds=float(raw.get("interval_seconds", 10)),
        timeout_seconds=float(raw.get("timeout_seconds", 2)),
        failure_threshold=int(raw.get("failure_threshold", 2)),
        database=raw.get("database", "netmon.db"),
        desktop_alerts=bool(alerts.get("desktop", True)),
        email=email,
    )
    if cfg.failure_threshold < 1:
        raise ValueError("failure_threshold must be at least 1")
    return cfg
