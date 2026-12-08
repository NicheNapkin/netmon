"""Send alerts when a device goes down or recovers.

Each alert channel ("notifier") has one method, send(subject, body).
AlertManager turns tracker events into messages and hands them to every
enabled notifier, on a background thread so a slow mail server never
freezes the monitoring loop.
"""
from __future__ import annotations

import logging
import platform
import shutil
import smtplib
import ssl
import subprocess
import threading
from email.message import EmailMessage
from typing import Protocol

from .config import Config, EmailConfig
from .tracker import Event, EventKind

log = logging.getLogger(__name__)


class Notifier(Protocol):
    name: str

    def send(self, subject: str, body: str) -> None: ...


# ---------------------------------------------------------------- email ---
class EmailNotifier:
    name = "email"

    def __init__(self, cfg: EmailConfig, timeout_s: float = 15):
        if not cfg.to_addrs:
            raise ValueError("email alerts are enabled but to_addrs is empty")
        self.cfg = cfg
        self.timeout_s = timeout_s

    def build_message(self, subject: str, body: str) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.cfg.from_addr or self.cfg.username
        msg["To"] = ", ".join(self.cfg.to_addrs)
        msg.set_content(body)
        return msg

    def send(self, subject: str, body: str) -> None:
        c = self.cfg
        msg = self.build_message(subject, body)
        context = ssl.create_default_context()  # verifies the server's certificate
        if c.smtp_port == 465:
            # Port 465: the connection is encrypted from the first byte ("implicit TLS")
            server = smtplib.SMTP_SSL(c.smtp_host, c.smtp_port, timeout=self.timeout_s, context=context)
        else:
            # Port 587 (or 25): connect in plain text, then upgrade with STARTTLS
            server = smtplib.SMTP(c.smtp_host, c.smtp_port, timeout=self.timeout_s)
        with server:
            if c.smtp_port != 465 and c.use_tls:
                server.starttls(context=context)
            if c.username:
                server.login(c.username, c.password)
            server.send_message(msg)


# -------------------------------------------------------------- desktop ---
class DesktopNotifier:
    """Desktop pop-up. Uses the `plyer` library if installed, otherwise
    falls back to the operating system's own notification command."""

    name = "desktop"

    def __init__(self, app_name: str = "netmon"):
        self.app_name = app_name
        try:
            from plyer import notification  # optional dependency
            self._plyer = notification
        except ImportError:
            self._plyer = None

    def send(self, subject: str, body: str) -> None:
        if self._plyer is not None:
            self._plyer.notify(title=subject, message=body[:250], app_name=self.app_name, timeout=10)
            return
        system = platform.system()
        if system == "Darwin":
            # AppleScript strings use double quotes; escape any in our text
            def esc(s: str) -> str:
                return s.replace("\\", "\\\\").replace('"', '\\"')
            script = f'display notification "{esc(body)}" with title "{esc(subject)}"'
            subprocess.run(["osascript", "-e", script], check=True, timeout=10)
        elif system == "Linux" and shutil.which("notify-send"):
            subprocess.run(["notify-send", "-a", self.app_name, subject, body], check=True, timeout=10)
        else:
            raise RuntimeError("no desktop notification method available; run: pip install plyer")


# -------------------------------------------------------------- manager ---
def format_event(event: Event) -> tuple[str, str]:
    d = event.device
    local_time = event.at.astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
    if event.kind == EventKind.WENT_DOWN:
        subject = f"[netmon] DOWN: {d.name} ({d.host})"
        body = (f"{d.name} ({d.host}) stopped responding to ping.\n"
                f"Down since: {local_time}\n"
                f"Reason: {event.reason or 'no reply'}")
    else:
        subject = f"[netmon] RECOVERED: {d.name} ({d.host})"
        body = (f"{d.name} ({d.host}) is responding again.\n"
                f"Recovered at: {local_time}\n"
                f"Total downtime: {format_duration(event.downtime_seconds or 0)}")
    return subject, body


def format_duration(seconds: float) -> str:
    seconds = int(round(seconds))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m {s}s"
    if m:
        return f"{m}m {s}s"
    return f"{s}s"


class AlertManager:
    def __init__(self, notifiers: list[Notifier], background: bool = True):
        self.notifiers = notifiers
        self.background = background
        self.history: list[str] = []  # recent alert lines, shown in the display

    @classmethod
    def from_config(cls, cfg: Config) -> "AlertManager":
        notifiers: list[Notifier] = []
        if cfg.desktop_alerts:
            notifiers.append(DesktopNotifier())
        if cfg.email.enabled:
            notifiers.append(EmailNotifier(cfg.email))
        return cls(notifiers)

    def handle(self, event: Event) -> None:
        subject, body = format_event(event)
        self.history.append(f"{event.at.astimezone():%H:%M:%S} {subject.removeprefix('[netmon] ')}")
        del self.history[:-20]
        log.warning(subject)
        for notifier in self.notifiers:
            if self.background:
                threading.Thread(target=self._safe_send, args=(notifier, subject, body), daemon=True).start()
            else:
                self._safe_send(notifier, subject, body)

    def _safe_send(self, notifier: Notifier, subject: str, body: str) -> None:
        # One broken channel (wrong SMTP password, no notification daemon)
        # must never crash the monitor or block the other channels.
        try:
            notifier.send(subject, body)
        except Exception as exc:
            log.error("%s alert failed: %s", notifier.name, exc)
            self.history.append(f"!! {notifier.name} alert failed: {exc}")
