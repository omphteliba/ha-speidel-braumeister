import asyncio

import pytest

from test_kit_transport import FixtureKit
from kit_client import KitError


async def test_live_view_shares_the_polling_session_and_drops_expired_input():
    class InteractiveKit(FixtureKit):
        def __init__(self):
            super().__init__()
            self.inputs = []

        async def _request(self, method, path, *, body=None, **kwargs):
            if path == "/input":
                assert self.owner == "ha"
                self.inputs.append(body)
                return 200, b"{}", {}
            code, data, headers = await super()._request(method, path, body=body, **kwargs)
            if path == "/frame":
                headers["X-Speidel-Control"] = "1"
            return code, data, headers

    kit = InteractiveKit()
    press = {"kind": "down", "x": 20, "y": 20}
    async with kit.display_session():
        assert await kit.display_frame(None) == (b"frame", "one", True)
        assert await kit.frame("one") == (None, "one")
        with pytest.raises(KitError, match="expired"):
            await kit.display_input(press, asyncio.get_running_loop().time() - 0.1)
        assert kit.inputs == []
        await kit.display_input(press, asyncio.get_running_loop().time() + 1)
        assert kit.inputs == [press]
        assert kit.calls.count(("POST", "/login")) == 1
        assert ("POST", "/logout") not in kit.calls
    with pytest.raises(KitError, match="ended"):
        await kit.display_input(press, None)
    assert kit.owner is None
    assert kit.calls.count(("POST", "/logout")) == 1
