"""Shared test fixtures. pytest loads this file automatically."""
from datetime import datetime, timezone

import pytest

from netmon.config import Device
from netmon.storage import Storage


@pytest.fixture
def storage():
    # ":memory:" = a throwaway SQLite database that lives only in RAM
    s = Storage(":memory:")
    yield s
    s.close()


@pytest.fixture
def router():
    return Device("Router", "10.0.0.1")


@pytest.fixture
def t0():
    return datetime(2026, 12, 8, 12, 0, 0, tzinfo=timezone.utc)
