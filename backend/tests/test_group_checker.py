"""The group verifier: one hall, one plate per member, each plate checked against that member."""

from app.agent.group import Member, check_group_plan
from tests.conftest import FACTS

SERVED = {
    (19, "Lunch"): frozenset(FACTS),
    (16, "Lunch"): frozenset({"chicken", "rice"}),
}
HALLS = {19: "Yahentamitsi", 16: "South Campus"}
AVA = Member(1, "Ava", frozenset({"dairy"}))
BEN = Member(2, "Ben", frozenset({"vegan"}))
CAL = Member(3, "Cal", frozenset())


def plate(member_id, *rec_nums):
    return {"member_id": member_id, "items": [{"rec_num": r, "servings": 1} for r in rec_nums]}


def check(plan, members=(AVA, BEN)):
    return check_group_plan(plan, "Lunch", list(members), SERVED, FACTS, HALLS)


def codes(result):
    return [v.code for v in result.violations]


def test_each_plate_fits_its_own_member():
    result = check({"hall_id": 19, "plates": [plate(1, "chicken", "rice"), plate(2, "tofu", "rice")]})
    assert result.passed, result.violations
    assert result.totals["1"]["calories"] == 520
    assert result.totals["2"]["protein_g"] == 25


def test_restrictions_are_per_member():
    # Mac and cheese is fine for Cal (no restrictions) but not for Ava (dairy).
    ok = check({"hall_id": 19, "plates": [plate(3, "mac"), plate(2, "tofu")]}, members=(CAL, BEN))
    assert ok.passed
    bad = check({"hall_id": 19, "plates": [plate(1, "mac"), plate(2, "tofu")]})
    assert codes(bad) == ["ALLERGEN"]
    v = bad.violations[0]
    assert v.member_id == 1 and v.rec_num == "mac"
    assert v.message.startswith("Ava: ")


def test_diet_checked_for_the_right_member():
    result = check({"hall_id": 19, "plates": [plate(1, "chicken"), plate(2, "chicken")]})
    assert codes(result) == ["DIET"]
    assert result.violations[0].member_id == 2


def test_missing_duplicate_and_unknown_members():
    result = check({"hall_id": 19, "plates": [plate(1, "rice"), plate(1, "rice"), plate(99, "rice")]})
    assert sorted(codes(result)) == ["DUPLICATE_MEMBER", "MISSING_MEMBER", "UNKNOWN_MEMBER"]


def test_everyone_eats_where_the_food_is_served():
    # Tofu isn't served at South Campus: one group, one hall.
    result = check({"hall_id": 16, "plates": [plate(1, "chicken"), plate(2, "tofu")]})
    assert codes(result) == ["NOT_ON_MENU"]


def test_closed_hall_is_one_violation():
    result = check({"hall_id": 51, "plates": [plate(1, "rice"), plate(2, "rice")]})
    assert codes(result) == ["HALL_NOT_SERVING"]


def test_unknown_allergens_unsafe_for_allergic_member_only():
    result = check({"hall_id": 19, "plates": [plate(1, "muffin"), plate(3, "muffin")]}, members=(AVA, CAL))
    assert codes(result) == ["ALLERGENS_UNKNOWN"]
    assert result.violations[0].member_id == 1
