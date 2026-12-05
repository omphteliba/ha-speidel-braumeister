"""Verify session ownership and conditional reads on the local controller."""

import asyncio
from pathlib import Path
import sys
from unittest.mock import AsyncMock, Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "custom_components/speidel_braumeister"))
from kit_client import KitAuthError, KitBusyError, KitClient, origin_for


class FixtureKit(KitClient):
    """Run the actual client against a controller with one local session."""

    def __init__(self):
        self._operation_lock = asyncio.Lock()
        self._password = "test"
        self._owns_session = False
        self._display_sessions = 0
        self._session = Mock()
        self._session.close = AsyncMock()
        self.owner = None
        self.calls = []

    async def _request(self, method, path, *, headers=None, body=None, query=None):
        self.calls.append((method, path))
        await asyncio.sleep(0)
        if path == "/login":
            if self.owner:
                return 409, b"", {}
            if body != {"password": "test"}:
                return 403, b"", {}
            self.owner = "ha"
            return 204, b"", {}
        assert self.owner == "ha"
        if path == "/logout":
            self.owner = None
            return 204, b"", {}
        if path == "/status":
            return 200, b'{"width": 800, "height": 480}', {}
        if path == "/frame":
            if headers.get("If-None-Match") == "one":
                return 304, b"", {}
            return 200, b"frame", {"ETag": "one"}
        raise AssertionError(path)


async def test_poll_and_image_share_the_device_without_overlapping_logins():
    kit = FixtureKit()
    status, (frame, tag) = await asyncio.gather(kit.status(), kit.frame(None))
    assert status["width"] == 800
    assert (frame, tag) == (b"frame", "one")
    assert await kit.frame(tag) == (None, tag)
    assert kit.owner is None
    assert len(kit.calls) == 9
    assert kit.calls[::3] == [("POST", "/login")] * 3
    assert kit.calls[2::3] == [("POST", "/logout")] * 3


async def test_busy_or_rejected_login_does_not_log_out_another_session():
    kit = FixtureKit()
    kit.owner = "browser"
    with pytest.raises(KitBusyError):
        await kit.status()
    assert kit.owner == "browser"
    kit.owner = None
    kit._password = "incorrect"
    with pytest.raises(KitAuthError):
        await kit.frame(None)
    await kit.close()
    assert kit.calls == [("POST", "/login"), ("POST", "/login")]


def test_local_https_origin():
    assert origin_for("https://KIT.local:8443/") == "https://kit.local:8443"
    for invalid in ("http://kit", "https://user@kit", "https://kit/api", "https://kit?redirect=x"):
        with pytest.raises(ValueError):
            origin_for(invalid)
