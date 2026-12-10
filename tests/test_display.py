from datetime import timedelta

from rich.console import Console

from netmon.display import build_view
from netmon.pinger import PingResult
from netmon.tracker import Tracker


def render(renderable) -> str:
    console = Console(width=140, record=True, color_system=None)
    console.print(renderable)
    return console.export_text()


def test_view_shows_status_and_response_time(storage, t0):
    from netmon.config import Device
    devices = [Device("Router", "10.0.0.1"), Device("Server", "10.0.0.2")]
    t = Tracker(devices, storage, failure_threshold=1)
    t.update(PingResult("10.0.0.1", True, 4.2), t0)
    t.update(PingResult("10.0.0.2", False, None, "Request timed out."), t0)

    text = render(build_view(list(t.states.values()), ["12:00:00 DOWN: Server"], 5, 10,
                             now=t0 + timedelta(seconds=90)))
    assert "Router" in text and "UP" in text and "4.2 ms" in text
    assert "DOWN" in text and "1m 30s" in text
    assert "Request timed out." in text
