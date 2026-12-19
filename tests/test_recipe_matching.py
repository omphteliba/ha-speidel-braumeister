"""Device recipe names (max. 14 characters, umlauts written out) matched to account recipes."""

import importlib
import sys
import types
from pathlib import Path
from types import SimpleNamespace

import pytest

from test_brew_display import load_coordinator

PACKAGE = "_recipe_matching_tests"
ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "speidel_braumeister"
pkg = types.ModuleType(PACKAGE)
pkg.__path__ = [str(ROOT)]
sys.modules.setdefault(PACKAGE, pkg)
web = importlib.import_module(f"{PACKAGE}.web_auth")

ACCOUNT = {
    11: {"name": "Münchner Dunkel"},
    12: {"name": "Berliner Weiße"},
    13: {"name": "West Coast IPA"},
    14: {"name": "IPA"},
    15: {"name": "Stone IPA Special"},
}


@pytest.mark.parametrize(("device_name", "account_id"), [
    ("Muenchner Dunk", 11),      # seen on 2026-12-19: umlaut written out and truncated
    ("muenchner  dunkel", 11),   # case and spacing
    ("Berliner Weiss", 12),      # ß written out
    ("IPA", 14),                 # the exact name wins over names that contain it
    ("Stone IPA Spec", 15),
    ("My IPA Clone", 14),        # device name contains the account name
    ("Pils", None),
    ("", None),
    (None, None),
])
def test_match_account_recipe(device_name, account_id):
    assert web.match_account_recipe(device_name, ACCOUNT) == account_id


def test_web_auth_uses_the_same_matching():
    auth = web.SpeidelWebAuth("", "")
    auth._account_recipes = ACCOUNT
    auth._device_recipes = {0: "Muenchner Dunk", 1: "Berliner Weiss", 2: "Pils"}
    auth._build_recipe_mapping()
    assert auth.recipe_mapping == {0: 11, 1: 12}
    assert auth.account_name_for("Muenchner Dunk") == "Münchner Dunkel"
    assert auth.account_name_for("Pils") is None


def test_bridge_brew_name_uses_account_name():
    module = load_coordinator("protocol_tests", None)
    obj = module.SpeidelBraumeisterDataCoordinator(None, None, "TEST")
    assert obj._account_brew_name("Muenchner Dunk") == "Muenchner Dunk"  # no MySpeidel login
    obj.web_auth = SimpleNamespace(account_name_for=lambda name: {"Muenchner Dunk": "Münchner Dunkel"}.get(name))
    assert obj._account_brew_name("Muenchner Dunk") == "Münchner Dunkel"
    assert obj._account_brew_name("Pils") == "Pils"
    assert obj._account_brew_name(None) is None
