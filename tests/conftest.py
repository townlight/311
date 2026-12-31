"""Configure test-only Agent-Ready defaults for Townlight 311."""
from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

os.environ.pop("TOWNLIGHT_311_AGENT_ACCESS_PATH", None)
os.environ.pop("TOWNLIGHT_PROFILE_ROOT", None)
os.environ.setdefault("TOWNLIGHT_311_TESTING", "1")
os.environ.setdefault("TOWNLIGHT_311_STAFF_API_KEY", "test-only-key")


@pytest.fixture(autouse=True)
def _reset_public_rate_limiter() -> Iterator[None]:
    from townlight_311.main import app

    limiter = getattr(app.state, "public_rate_limiter", None)
    if limiter is not None:
        limiter.reset()
    yield
