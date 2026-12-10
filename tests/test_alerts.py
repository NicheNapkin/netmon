from datetime import timedelta

import pytest

from netmon import alerts
from netmon.alerts import AlertManager, EmailNotifier, format_duration, format_event
from netmon.config import EmailConfig
from netmon.tracker import Event, EventKind


@pytest.mark.parametrize("seconds, text", [(5, "5s"), (65, "1m 5s"), (3725, "1h 2m 5s")])
def test_format_duration(seconds, text):
    assert format_duration(seconds) == text


def test_down_and_recovered_messages(router, t0):
    subject, body = format_event(Event(EventKind.WENT_DOWN, router, t0, reason="no reply"))
    assert subject == "[netmon] DOWN: Router (10.0.0.1)"
    assert "no reply" in body

    subject, body = format_event(Event(EventKind.RECOVERED, router, t0, downtime_seconds=90))
    assert subject.startswith("[netmon] RECOVERED")
    assert "1m 30s" in body


class FakeSMTP:
    """Stands in for smtplib.SMTP and remembers what it was asked to do."""
    instances = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port, self.calls, self.sent = host, port, [], []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user, password))

    def send_message(self, msg):
        self.sent.append(msg)


def test_email_uses_starttls_and_login(monkeypatch):
    FakeSMTP.instances.clear()
    monkeypatch.setattr(alerts.smtplib, "SMTP", FakeSMTP)
    cfg = EmailConfig(enabled=True, smtp_host="smtp.test", smtp_port=587, username="me@test",
                      password="secret", from_addr="me@test", to_addrs=["a@test", "b@test"])
    EmailNotifier(cfg).send("Subject!", "Body")

    smtp = FakeSMTP.instances[0]
    assert smtp.calls == ["starttls", ("login", "me@test", "secret")]
    msg = smtp.sent[0]
    assert msg["Subject"] == "Subject!" and msg["To"] == "a@test, b@test"


def test_email_requires_recipients():
    with pytest.raises(ValueError):
        EmailNotifier(EmailConfig(enabled=True, to_addrs=[]))


class Recorder:
    name = "recorder"

    def __init__(self):
        self.sent = []

    def send(self, subject, body):
        self.sent.append(subject)


class Broken:
    name = "broken"

    def send(self, subject, body):
        raise RuntimeError("SMTP password wrong")


def test_one_broken_channel_does_not_stop_the_others(router, t0):
    good = Recorder()
    manager = AlertManager([Broken(), good], background=False)
    manager.handle(Event(EventKind.WENT_DOWN, router, t0))  # must not raise
    assert good.sent == ["[netmon] DOWN: Router (10.0.0.1)"]
    assert any("broken alert failed" in line for line in manager.history)
