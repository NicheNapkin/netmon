"""Turn individual ping results into device states and UP/DOWN events.

Each device is a small state machine:

    UNKNOWN --reply--> UP
    UNKNOWN / UP --N failures in a row--> DOWN   (emits WENT_DOWN, opens an outage)
    DOWN --reply--> UP                           (emits RECOVERED, closes the outage)

N is `failure_threshold` from the config.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum

from .config import Device
from .pinger import PingResult
from .storage import Storage


class Status(str, Enum):
    UNKNOWN = "UNKNOWN"
    UP = "UP"
    DOWN = "DOWN"


class EventKind(str, Enum):
    WENT_DOWN = "WENT_DOWN"
    RECOVERED = "RECOVERED"


@dataclass
class Event:
    kind: EventKind
    device: Device
    at: datetime
    reason: str | None = None
    downtime_seconds: float | None = None  # only for RECOVERED


@dataclass
class DeviceState:
    device: Device
    status: Status = Status.UNKNOWN
    consecutive_failures: int = 0
    last_response_ms: float | None = None
    last_checked: datetime | None = None
    last_error: str | None = None
    first_failure_at: datetime | None = None  # start of the current failure streak
    down_since: datetime | None = None
    outage_id: int | None = None
    checks: int = 0
    successes: int = 0

    @property
    def uptime_percent(self) -> float | None:
        return 100 * self.successes / self.checks if self.checks else None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Tracker:
    def __init__(self, devices: list[Device], storage: Storage, failure_threshold: int = 2):
        self.storage = storage
        self.failure_threshold = failure_threshold
        self.states: dict[str, DeviceState] = {d.host: DeviceState(d) for d in devices}
        self._resume_open_outages()

    def _resume_open_outages(self) -> None:
        """If the app stopped while a device was down, pick that outage back up
        instead of leaving it open forever or alerting about it twice."""
        for outage in self.storage.open_outages():
            state = self.states.get(outage.host)
            if state is None:
                continue  # device was removed from the config
            state.status = Status.DOWN
            state.down_since = outage.started_at
            state.outage_id = outage.id
            state.consecutive_failures = self.failure_threshold

    def update(self, result: PingResult, now: datetime | None = None) -> Event | None:
        now = now or utcnow()
        state = self.states[result.host]
        dev = state.device
        state.checks += 1
        state.last_checked = now
        self.storage.record_check(now, dev.name, dev.host, result.reachable, result.response_ms)

        if result.reachable:
            state.successes += 1
            state.last_response_ms = result.response_ms
            state.last_error = None
            state.consecutive_failures = 0
            state.first_failure_at = None
            if state.status == Status.DOWN:
                return self._recover(state, now)
            state.status = Status.UP
            return None

        # No reply
        state.last_response_ms = None
        state.last_error = result.error
        state.consecutive_failures += 1
        if state.consecutive_failures == 1:
            state.first_failure_at = now
        if state.status != Status.DOWN and state.consecutive_failures >= self.failure_threshold:
            return self._go_down(state, result.error)
        return None

    def _go_down(self, state: DeviceState, reason: str | None) -> Event:
        # The outage really started at the first failed check, not when we became sure.
        started = state.first_failure_at
        state.status = Status.DOWN
        state.down_since = started
        state.outage_id = self.storage.open_outage(state.device.name, state.device.host, started, reason)
        return Event(EventKind.WENT_DOWN, state.device, started, reason=reason)

    def _recover(self, state: DeviceState, now: datetime) -> Event:
        duration = self.storage.close_outage(state.outage_id, now)
        state.status = Status.UP
        state.down_since = None
        state.outage_id = None
        return Event(EventKind.RECOVERED, state.device, now, downtime_seconds=duration)
