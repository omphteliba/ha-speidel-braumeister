"""Next hop addition, replayed with the messages of a real brew (2026-12-19, Münchner Dunkel).

The recipe boils 70 minutes with hop additions 60 and 20 minutes before the end. The
messages are the state changes the Braumeister Bridge logged during the boil.
"""

import pytest

from test_brew_display import load_coordinator

ENVELOPE = "V1.1.27 Sep 12 2018;1234567890ABCDEF;1793380000;{};00000000;00000000"
RECIPE = "0X45X45X15X52X17X63X46X72X39X78X16X70X103X60X20X0X0X0X0.Muenchner Dunk"

# (bm_stat fields, expected next hop addition as (minutes, number) or None)
BOIL = [
    # heating to boil: the boil timer has not started
    ("0X13:08XCX3010X1030X 77.5X4200X0X1X0X5X0X215XA00SXPHX000X0X0X0", None),
    # boil started: first addition in 10 min (field 18, the device's own count, says 9)
    ("0X13:49XCX3070X1030X100.0X4200X1X1X0X5X0X239XA00SXqHX000X0X0X9", (10, 1)),
    # first hop alarm
    ("0X13:59XCX3080X1030X100.0X4200X602X1X0X5X0X250XA00SXqHX010X0X0X65535", (0, 1)),
    # confirmed: second addition in 40 min (field 18: 39)
    ("0X14:00XCX3070X1030X100.0X4200X644X1X0X5X1X250XA00SXqHX000X0X0X39", (40, 2)),
    # second hop alarm
    ("0X14:39XCX3080X1030X100.0X4200X3001X1X0X5X1X293XA00SXqHX010X0X0X65535", (0, 2)),
    # confirmed: no more additions (field 18 counts to the end of the boil: 19)
    ("0X14:40XCX3070X1030X100.0X4200X3019X1X0X5X2X293XA00SXqHX000X0X0X19", None),
    # brew finished
    ("0X14:59XCX3450X1030X100.0X4200X4200X1X0X5X-1X314XA00SXpHX010X0X0X0", None),
]


@pytest.mark.parametrize(("fields", "expected"), BOIL)
def test_next_hop_addition_during_real_boil(dp, fields, expected):
    parsed = dp.parse_bm_stat(ENVELOPE.format(fields))
    recipe = dp.parse_recipe_line(RECIPE)
    assert parsed["recipe_slot"] == recipe["slot"] == 0
    hop = dp.next_hop_addition(recipe, parsed["state_code"], parsed["remaining_seconds"])
    if expected is None:
        assert hop is None
    else:
        assert (hop["minutes"], hop["number"], hop["total"]) == (*expected, 2)
        assert hop["minutes_before_end"] == (60, 20)[expected[1] - 1]


def test_next_hop_addition_edge_cases(dp):
    recipe = {"slot": 0, "boil_minutes": 30, "hop_additions": [10, 45, 30, 20]}
    # 45 min in a 30-min boil is skipped by the device; the order of the list does not matter
    # 30 min before the end of a 30-min boil is due right at its start, so the next is 20 min
    assert dp.next_hop_addition(recipe, 3070, 1799) == {
        "minutes": 10, "number": 2, "total": 3, "minutes_before_end": 20}
    # During the alarm at the start of the boil, it is the first addition
    assert dp.next_hop_addition(recipe, 3080, 1799)["number"] == 1
    # Rounded up: 61 s to go is 2 minutes
    assert dp.next_hop_addition(recipe, 3070, 20 * 60 + 61)["minutes"] == 2
    # Shortly before a hop addition (3075) it is still counted as the boil
    assert dp.next_hop_addition(recipe, 3075, 20 * 60 + 3)["minutes"] == 1
    # No recipe, no hops, no timer, or not boiling
    assert dp.next_hop_addition(None, 3070, 600) is None
    assert dp.next_hop_addition({"boil_minutes": 60, "hop_additions": []}, 3070, 600) is None
    assert dp.next_hop_addition(recipe, 3070, None) is None
    assert dp.next_hop_addition(recipe, 2820, 600) is None


def test_coordinator_exposes_next_hop_addition(dp):
    module = load_coordinator("protocol_tests", None)
    obj = module.SpeidelBraumeisterDataCoordinator(None, None, "TEST")
    obj._recipes = [dp.parse_recipe_line(RECIPE)]
    parsed = dp.parse_bm_stat(ENVELOPE.format(BOIL[3][0]))
    cleaned = obj._clean_data(parsed)
    assert cleaned["next_hop_addition"] == {
        "minutes": 40, "number": 2, "total": 2, "minutes_before_end": 20}
    # Another recipe in the running slot: no match, no guess
    obj._recipes = [{**obj._recipes[0], "slot": 1}]
    assert obj._clean_data(parsed)["next_hop_addition"] is None
