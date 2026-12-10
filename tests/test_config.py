import pytest

from netmon.config import load_config


def write(tmp_path, text):
    p = tmp_path / "config.yaml"
    p.write_text(text)
    return p


def test_loads_devices_and_defaults(tmp_path):
    cfg = load_config(write(tmp_path, "devices:\n  - {name: R, host: 10.0.0.1}\n  - {host: 8.8.8.8}\n"))
    assert [d.host for d in cfg.devices] == ["10.0.0.1", "8.8.8.8"]
    assert cfg.devices[1].name == "8.8.8.8"  # name falls back to the host
    assert cfg.interval_seconds == 10
    assert cfg.failure_threshold == 2
    assert cfg.email.enabled is False


def test_no_devices_is_an_error(tmp_path):
    with pytest.raises(ValueError):
        load_config(write(tmp_path, "interval_seconds: 5\n"))


def test_bad_threshold_is_an_error(tmp_path):
    with pytest.raises(ValueError):
        load_config(write(tmp_path, "failure_threshold: 0\ndevices:\n  - {host: a}\n"))


def test_password_from_environment_wins(tmp_path, monkeypatch):
    monkeypatch.setenv("NETMON_SMTP_PASSWORD", "from-env")
    cfg = load_config(write(tmp_path, "devices:\n  - {host: a}\nalerts:\n  email:\n    password: in-file\n"))
    assert cfg.email.password == "from-env"


def test_example_config_is_valid():
    cfg = load_config("config.example.yaml")
    assert len(cfg.devices) >= 1
