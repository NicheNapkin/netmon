"""Build the live terminal view with the `rich` library."""
from __future__ import annotations

from datetime import datetime, timezone

from rich.console import Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .alerts import format_duration
from .tracker import DeviceState, Status

STATUS_STYLE = {
    Status.UP: ("● UP", "bold green"),
    Status.DOWN: ("● DOWN", "bold red"),
    Status.UNKNOWN: ("● ...", "yellow"),
}


def latency_style(ms: float) -> str:
    if ms < 50:
        return "green"
    if ms < 200:
        return "yellow"
    return "red"


def build_table(states: list[DeviceState], now: datetime | None = None) -> Table:
    now = now or datetime.now(timezone.utc)
    table = Table(expand=True, header_style="bold cyan")
    table.add_column("Device", no_wrap=True)
    table.add_column("Host", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Response", justify="right")
    table.add_column("Uptime", justify="right")
    table.add_column("Down for", no_wrap=True)
    table.add_column("Details", no_wrap=True, overflow="ellipsis", min_width=20, ratio=1)

    for s in states:
        label, style = STATUS_STYLE[s.status]
        status = Text(label, style=style)
        # Warn while failures are piling up but the threshold isn't reached yet
        if s.status != Status.DOWN and s.consecutive_failures:
            status = Text(f"● FAILING ({s.consecutive_failures})", style="bold yellow")

        if s.last_response_ms is not None:
            response = Text(f"{s.last_response_ms:.1f} ms", style=latency_style(s.last_response_ms))
        else:
            response = Text("—", style="dim")

        uptime = f"{s.uptime_percent:.1f}%" if s.uptime_percent is not None else "—"

        if s.status == Status.DOWN and s.down_since:
            when = Text(format_duration((now - s.down_since).total_seconds()), style="red")
        else:
            when = Text("—", style="dim")

        table.add_row(s.device.name, s.device.host, status, response, uptime, when,
                      Text(s.last_error or "", style="dim"))
    return table


def build_view(states: list[DeviceState], alerts: list[str], seconds_to_next: float,
               interval: float, now: datetime | None = None) -> Panel:
    up = sum(1 for s in states if s.status == Status.UP)
    down = sum(1 for s in states if s.status == Status.DOWN)
    checked = [s.last_checked for s in states if s.last_checked]
    last = max(checked).astimezone().strftime("%H:%M:%S") if checked else "—"
    header = Text.assemble(
        ("UP ", "green"), (str(up), "bold green"), "   ",
        ("DOWN ", "red"), (str(down), "bold red"), "   ",
        (f"last check {last}   next in {max(0, seconds_to_next):.0f}s (every {interval:g}s)   Ctrl+C to quit", "dim"),
    )
    alert_lines = Text("\n".join(alerts[-5:]) if alerts else "No alerts yet", style="dim" if not alerts else "")
    return Panel(
        Group(header, build_table(states, now), Panel(alert_lines, title="Recent alerts", border_style="dim")),
        title="[bold]netmon[/bold] network monitor",
        border_style="red" if down else "green",
    )
