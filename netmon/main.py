"""Command-line entry point: the monitoring loop."""
from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import datetime, timezone

from rich.console import Console
from rich.live import Live

from .alerts import AlertManager, format_duration
from .config import Device, load_config
from .display import build_table, build_view
from .pinger import ping_many
from .storage import Storage
from .tracker import Event, EventKind, Tracker

console = Console()


def run_round(tracker: Tracker, alerts: AlertManager, timeout_s: float) -> list[Event]:
    """Ping every device once, update states, fire alerts. Returns the events."""
    results = ping_many(list(tracker.states), timeout_s)
    events = []
    for host, result in results.items():
        event = tracker.update(result)
        if event:
            alerts.handle(event)
            events.append(event)
    return events


def cmd_test_alert(alerts: AlertManager) -> int:
    if not alerts.notifiers:
        console.print("[yellow]No alert channels are enabled in the config.[/yellow]")
        return 1
    alerts.background = False  # wait for the result so we can report it
    event = Event(EventKind.WENT_DOWN, Device("Test device", "192.0.2.1"),
                  datetime.now(timezone.utc), reason="this is a test alert from netmon")
    alerts.handle(event)
    failures = [h for h in alerts.history if h.startswith("!!")]
    for name in (n.name for n in alerts.notifiers):
        failed = any(f"{name} alert failed" in h for h in failures)
        console.print(f"{name}: " + ("[red]FAILED[/red]" if failed else "[green]sent[/green]"))
    for f in failures:
        console.print(f"[red]{f}[/red]")
    return 1 if failures else 0


def cmd_history(storage: Storage, limit: int) -> int:
    from rich.table import Table
    table = Table(title=f"Last {limit} outages", header_style="bold cyan")
    for col in ("Device", "Host", "Started", "Ended", "Duration", "Reason"):
        table.add_column(col)
    for o in storage.recent_outages(limit):
        table.add_row(
            o.device, o.host,
            o.started_at.astimezone().strftime("%Y-%m-%d %H:%M:%S"),
            o.ended_at.astimezone().strftime("%Y-%m-%d %H:%M:%S") if o.ended_at else "[red]still down[/red]",
            format_duration(o.duration_seconds) if o.duration_seconds is not None else "—",
            o.reason or "",
        )
    console.print(table)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="netmon", description="Ping-based network monitor with alerts")
    parser.add_argument("-c", "--config", default="config.yaml", help="path to the config file")
    parser.add_argument("--once", action="store_true", help="check every device once, print the table and exit")
    parser.add_argument("--test-alert", action="store_true", help="send a test alert on every enabled channel")
    parser.add_argument("--history", type=int, nargs="?", const=20, metavar="N",
                        help="show the last N recorded outages (default 20) and exit")
    args = parser.parse_args(argv)

    # Log to a file: printing to the terminal would scramble the live table
    logging.basicConfig(filename="netmon.log", level=logging.INFO,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    try:
        cfg = load_config(args.config)
    except FileNotFoundError:
        console.print(f"[red]Config file not found: {args.config}[/red]\n"
                      "Copy config.example.yaml to config.yaml and edit it.")
        return 2
    except (ValueError, KeyError, TypeError) as exc:
        console.print(f"[red]Invalid config: {exc}[/red]")
        return 2

    storage = Storage(cfg.database)
    if args.history is not None:
        return cmd_history(storage, args.history)

    alerts = AlertManager.from_config(cfg)
    if args.test_alert:
        return cmd_test_alert(alerts)

    tracker = Tracker(cfg.devices, storage, cfg.failure_threshold)

    if args.once:
        run_round(tracker, alerts, cfg.timeout_seconds)
        console.print(build_table(list(tracker.states.values())))
        time.sleep(1)  # give background alert threads a moment to finish
        return 0

    states = list(tracker.states.values())
    try:
        with Live(build_view(states, alerts.history, 0, cfg.interval_seconds),
                  console=console, refresh_per_second=4, screen=False) as live:
            while True:
                started = time.monotonic()
                run_round(tracker, alerts, cfg.timeout_seconds)
                # Sleep in small slices so the countdown updates and Ctrl+C is instant
                while (remaining := cfg.interval_seconds - (time.monotonic() - started)) > 0:
                    live.update(build_view(states, alerts.history, remaining, cfg.interval_seconds))
                    time.sleep(min(0.5, remaining))
    except KeyboardInterrupt:
        console.print("\n[dim]Stopped. Downtime history is saved in[/dim] " + cfg.database)
    finally:
        storage.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
