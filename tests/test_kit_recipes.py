"""Verify create-only uploads against a controller with a populated recipe list."""

import asyncio
from copy import deepcopy
from uuid import uuid4

import pytest

from test_kit_transport import FixtureKit
from kit_client import KitBusyError, KitError


RECIPE = {
    "name": "Wheat ale", "style": "Weizen", "notes": "",
    "brew": {"rests": [{"id": "", "temperature": 62, "duration": 30}]},
    "additions": [], "fermentation": [], "maturation": [],
}


class RecipeKit(FixtureKit):
    def __init__(self):
        super().__init__()
        self.old = str(uuid4())
        self.new = str(uuid4())
        self.stored = {self.old: {"uuid": self.old, "name": "Existing beer", "style": "Pils", "revision": "3"}}
        self.posts = 0
        self.allow_control = True
        self.lose_reply = False
        self.wrong_readback = False
        self.change_existing = False

    async def _json(self, path, query=None):
        assert self.owner == "ha"
        await asyncio.sleep(0)
        if path == "/status":
            return {"control": self.allow_control, "width": 800, "height": 480}
        if path == "/recipes":
            rows = list(self.stored.values())
            n = query["offset"]
            return {"items": rows[n:n + 1], "next": n + 1 if n + 1 < len(rows) else -1}
        if path == "/recipes/new":
            return {"uuid": self.new, "revision": "", "readOnly": False, "brewing": True}
        if path == "/recipes/item":
            item = deepcopy(self.stored[query["uuid"]])
            if self.wrong_readback:
                item["brew"]["rests"] = []
            return item
        raise AssertionError(path)

    async def _request(self, method, path, *, body=None, **kwargs):
        if path != "/recipes/save":
            return await super()._request(method, path, body=body, **kwargs)
        assert self.owner == "ha"
        assert method == "POST"
        assert body["uuid"] not in self.stored
        self.posts += 1
        self.stored[body["uuid"]] = {**body, "revision": "1"}
        if self.change_existing:
            self.stored[self.old]["revision"] = "4"
        if self.lose_reply:
            raise KitError("Timed out")
        return 200, b"", {}


async def test_saved_once_even_if_the_reply_is_lost():
    kit = RecipeKit()
    existing = deepcopy(kit.stored[kit.old])
    kit.lose_reply = True
    result = await kit.add_recipe(RECIPE)
    assert (result["result"], result["before"], result["after"]) == ("confirmed", 1, 2)
    assert kit.stored[kit.old] == existing
    result = await kit.add_recipe({**RECIPE, "name": " WHEAT ALE "})
    assert result["result"] == "already_exists"
    assert kit.posts == 1


async def test_two_calls_add_one_recipe_and_release_the_session():
    kit = RecipeKit()
    results = await asyncio.gather(kit.add_recipe(RECIPE), kit.add_recipe(RECIPE))
    assert {r["result"] for r in results} == {"confirmed", "already_exists"}
    assert kit.posts == 1 and kit.owner is None


async def test_rejects_reused_or_caller_supplied_identity_before_saving():
    kit = RecipeKit()
    kit.new = kit.old
    with pytest.raises(KitError):
        await kit.add_recipe(RECIPE)
    for fields in ({"uuid": kit.old}, {"brew": {"rests": [{"id": kit.old}]}}):
        with pytest.raises(KitError):
            await kit.add_recipe({**RECIPE, **fields})
    assert kit.posts == 0


async def test_requires_available_session_and_device_control_permission():
    kit = RecipeKit()
    kit.owner = "browser"
    with pytest.raises(KitBusyError):
        await kit.add_recipe(RECIPE)
    assert kit.owner == "browser"
    kit.owner = None
    kit.allow_control = False
    with pytest.raises(KitError):
        await kit.add_recipe(RECIPE)
    assert kit.posts == 0


@pytest.mark.parametrize("mismatch", ["wrong_readback", "change_existing"])
async def test_unexpected_changes_cannot_confirm_or_repeat_the_save(mismatch):
    kit = RecipeKit()
    setattr(kit, mismatch, True)
    assert (await kit.add_recipe(RECIPE))["result"] == "outcome_unknown"
    assert kit.posts == 1
