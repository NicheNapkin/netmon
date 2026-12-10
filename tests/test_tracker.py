from datetime import timedelta

from netmon.pinger import PingResult
from netmon.tracker import EventKind, Status, Tracker


def ok(host="10.0.0.1"):
    return PingResult(host, True, 5.0)


def fail(host="10.0.0.1"):
    return PingResult(host, False, None, "no reply")


def run(tracker, results, t0, step=10):
    """Feed results 10 seconds apart; return the events that came out."""
    events = []
    for i, r in enumerate(results):
        ev = tracker.update(r, t0 + timedelta(seconds=step * i))
        if ev:
            events.append(ev)
    return events


def test_first_reply_marks_up(storage, router, t0):
    t = Tracker([router], storage)
    assert t.update(ok(), t0) is None
    assert t.states[router.host].status == Status.UP


def test_single_failure_does_not_alert(storage, router, t0):
    t = Tracker([router], storage, failure_threshold=2)
    assert run(t, [ok(), fail(), ok()], t0) == []
    assert storage.recent_outages() == []


def test_goes_down_after_threshold_then_recovers(storage, router, t0):
    t = Tracker([router], storage, failure_threshold=2)
    events = run(t, [ok(), fail(), fail(), fail(), ok()], t0)

    assert [e.kind for e in events] == [EventKind.WENT_DOWN, EventKind.RECOVERED]
    # The outage starts at the FIRST failure (t0+10s), not when we became sure (t0+20s)
    assert events[0].at == t0 + timedelta(seconds=10)
    assert events[1].downtime_seconds == 30

    (outage,) = storage.recent_outages()
    assert outage.started_at == t0 + timedelta(seconds=10)
    assert outage.ended_at == t0 + timedelta(seconds=40)
    assert outage.duration_seconds == 30


def test_only_one_down_alert_per_outage(storage, router, t0):
    t = Tracker([router], storage, failure_threshold=1)
    events = run(t, [fail()] * 10, t0)
    assert len(events) == 1


def test_uptime_percent(storage, router, t0):
    t = Tracker([router], storage, failure_threshold=5)
    run(t, [ok(), ok(), ok(), fail()], t0)
    assert t.states[router.host].uptime_percent == 75.0


def test_resumes_open_outage_after_restart(storage, router, t0):
    first = Tracker([router], storage, failure_threshold=1)
    run(first, [fail()], t0)  # app "crashes" while the router is down

    second = Tracker([router], storage, failure_threshold=1)
    state = second.states[router.host]
    assert state.status == Status.DOWN
    assert run(second, [fail()], t0 + timedelta(minutes=1)) == []  # no duplicate alert

    ev = second.update(ok(), t0 + timedelta(minutes=2))
    assert ev.kind == EventKind.RECOVERED
    assert ev.downtime_seconds == 120
    assert storage.open_outages() == []
