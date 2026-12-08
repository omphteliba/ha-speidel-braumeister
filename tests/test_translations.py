"""Consistency checks for the translation files."""

import json

import pytest

from conftest import ROOT

COMPONENT = ROOT / "custom_components" / "speidel_braumeister"
FILES = {
    "strings": COMPONENT / "strings.json",
    "en": COMPONENT / "translations" / "en.json",
    "de": COMPONENT / "translations" / "de.json",
}


def load(name: str) -> dict:
    return json.loads(FILES[name].read_text(encoding="utf-8"))


def keys(tree: dict, prefix: str = "") -> set[str]:
    out = set()
    for key, value in tree.items():
        path = f"{prefix}.{key}" if prefix else key
        out |= keys(value, path) if isinstance(value, dict) else {path}
    return out


def test_strings_matches_english():
    assert load("strings") == load("en")


def test_german_has_same_keys_as_english():
    assert keys(load("de")) == keys(load("en"))


@pytest.mark.parametrize("sensor", ["pump_status", "heating_status"])
@pytest.mark.parametrize(("lang", "on", "off"), [("en", "On", "Off"), ("de", "Ein", "Aus")])
def test_actuator_states_translated(sensor, lang, on, off):
    assert load(lang)["entity"]["sensor"][sensor]["state"] == {"on": on, "off": off}


@pytest.mark.parametrize("lang", ["en", "de"])
def test_sensor_names_unique(lang):
    names = [s["name"] for s in load(lang)["entity"]["sensor"].values()]
    assert len(names) == len(set(names)), names


def test_icons_cover_translated_entities_and_actions():
    """icons.json holds the entity and action icons; every key must exist and every icon be an mdi: icon."""
    icons = json.loads((COMPONENT / "icons.json").read_text(encoding="utf-8"))
    entities = load("en")["entity"]
    for platform, entries in icons["entity"].items():
        assert set(entries) <= set(entities[platform]), platform
    assert set(icons["entity"]["sensor"]) == set(entities["sensor"])
    assert set(icons["services"]) == set(load("en")["services"])
    found = [v for e in icons["entity"].values() for i in e.values() for v in [i["default"], *i.get("state", {}).values()]]
    found += [s["service"] for s in icons["services"].values()]
    assert all(v.startswith("mdi:") for v in found), found


def test_entities_do_not_override_icons_in_code():
    """Icons come from icons.json; a hard-coded icon in code would replace them."""
    for path in COMPONENT.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        assert "def icon(" not in text and "icon=" not in text, path.name


def test_exception_keys_used_in_code_are_translated():
    """Every translated exception raised in code has a message in the translations."""
    import re

    used = set()
    for path in COMPONENT.glob("*.py"):
        text = path.read_text(encoding="utf-8")
        used |= set(re.findall(r'translation_domain=DOMAIN, translation_key="(\w+)"', text))
        used |= set(re.findall(r'_error\(\s*\w+, "(\w+)"', text))
    messages = load("en")["exceptions"]
    assert used and used <= set(messages), used - set(messages)
    for name, entry in messages.items():
        assert set(re.findall(r"{(\w+)}", entry["message"])) == set(
            re.findall(r"{(\w+)}", load("de")["exceptions"][name]["message"])
        ), name


def test_repair_issues_translated_with_same_placeholders():
    """Every repair issue raised in code has a title and description in both languages."""
    import re

    issues = load("en")["issues"]
    assert 'translation_key="rtc_offset"' in (COMPONENT / "rtc_repair.py").read_text(encoding="utf-8")
    assert "rtc_offset" in issues
    for name, entry in issues.items():
        for field in ("title", "description"):
            assert set(re.findall(r"{(\w+)}", entry[field])) == set(
                re.findall(r"{(\w+)}", load("de")["issues"][name][field])
            ), (name, field)
