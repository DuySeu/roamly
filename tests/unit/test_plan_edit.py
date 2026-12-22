from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from domain.plan import (
    Accommodation,
    ChecklistItem,
    Day,
    Plan,
    PlanItem,
    TransportOption,
    assign_ids,
)
from domain.plan_edit import (
    AddItem,
    AddTransportOption,
    Change,
    ChooseTransportOption,
    EditOp,
    EditRejected,
    EditResult,
    EditScope,
    ItemChanges,
    KeptPrice,
    MoveItem,
    PlanEdit,
    RemoveItem,
    ReplaceDay,
    SetAccommodation,
    UpdateChecklist,
    UpdateItem,
    apply_edit,
    apply_op,
)
from domain.plan_rules import check_plan
from domain.trip_request import TripRequest
from tests.fixtures.builders import (
    BANGKOK_SOURCE_IDS,
    DALAT_SOURCE_IDS,
    bangkok_plan,
    bangkok_request,
    dalat_plan,
    dalat_request,
)

PLAN = dalat_plan()
REQ = dalat_request()


DAY_OPS = {"add_item", "update_item", "remove_item", "move_item", "replace_day", "update_checklist"}
EDIT_OP: TypeAdapter[EditOp] = TypeAdapter(EditOp)


# An edit of the given operations, as the model may send it
def edit(*ops: Any) -> PlanEdit:
    return PlanEdit(ops=ops, explanation="x")


# Run the operations with every day in scope; those only code uses go through apply_op
def run(plan: Plan, ops: PlanEdit | tuple[Any, ...], request: TripRequest) -> EditResult:
    scope = EditScope(frozenset(d.date for d in plan.days), checklist=True)
    if isinstance(ops, PlanEdit):
        return apply_edit(plan, ops, request, scope)
    changed = []
    for op in ops:
        plan, change = apply_op(plan, EDIT_OP.validate_python(op), request)
        changed.append(change)
    return EditResult(assign_ids(plan), changed)


# The operations as an edit when the model may send them all, else as they are
def ops_of(*ops: Any) -> PlanEdit | tuple[Any, ...]:
    names = {op["op"] if isinstance(op, dict) else op.op for op in ops}
    return edit(*ops) if names <= DAY_OPS else ops


# All items of a plan in order
def all_items(plan: Plan) -> list[PlanItem]:
    return [i for d in plan.days for i in d.items]


# One item by id
def item_of(plan: Plan, item_id: str) -> PlanItem:
    return next(i for i in all_items(plan) if i.id == item_id)


# One option by id
def option_of(plan: Plan, option_id: str) -> TransportOption:
    return next(o for o in plan.transport_options if o.id == option_id)


# A new flight option for a leg
def flight(leg: str = "outbound", price: int = 1200000) -> TransportOption:
    return TransportOption.model_validate(
        {
            "leg": leg,
            "mode": "flight",
            "summary": "Bamboo SGN - DLI",
            "depart": "2026-12-20T09:00",
            "duration_minutes": 55,
            "price_per_person": price,
        }
    )


def test_remove_item_leaves_every_other_item_unchanged():
    result = run(PLAN, ops_of(RemoveItem(op="remove_item", item_id="it_8")), REQ)
    before = [i for i in all_items(PLAN) if i.id != "it_8"]
    assert all_items(result.plan) == before
    assert result.changed == [Change("remove_item", title="Nhà thờ Con Gà và Dinh Bảo Đại")]


def test_unknown_item_id_is_rejected():
    with pytest.raises(EditRejected) as raised:
        run(PLAN, ops_of(RemoveItem(op="remove_item", item_id="it_99")), REQ)
    assert raised.value.errors == ["remove_item: unknown item id it_99"]


def test_every_problem_in_an_edit_is_reported_and_the_input_is_untouched():
    ops = (
        RemoveItem(op="remove_item", item_id="it_98"),
        UpdateItem(op="update_item", item_id="it_99", changes=ItemChanges(title="x")),
    )
    with pytest.raises(EditRejected) as raised:
        run(PLAN, ops_of(*ops), REQ)
    assert len(raised.value.errors) == 2


def test_update_item_changes_only_the_given_fields():
    changes = ItemChanges(price_per_person=Decimal(90000), note="book ahead")
    result = run(PLAN, ops_of(UpdateItem(op="update_item", item_id="it_6", changes=changes)), REQ)
    new, old = item_of(result.plan, "it_6"), item_of(PLAN, "it_6")
    assert (new.price_per_person, new.note) == (Decimal(90000), "book ahead")
    assert (
        new.model_copy(update={"price_per_person": old.price_per_person, "note": old.note}) == old
    )


# An update that only moves an item out of the way
def make_room(item_id: str, **changes: Any) -> UpdateItem:
    return UpdateItem(
        op="update_item", item_id=item_id, reason="make_room", changes=ItemChanges(**changes)
    )


def test_make_room_may_change_only_the_times():
    result = run(PLAN, ops_of(make_room("it_3", start_time="16:30", end_time="18:30")), REQ)
    moved = item_of(result.plan, "it_3")
    assert (moved.start_time, moved.end_time) == ("16:30", "18:30")
    assert result.changed == [
        Change("retime_item", title=moved.title, old_slot="16:00-18:00", new_slot="16:30-18:30")
    ]


def test_make_room_that_renames_is_rejected():
    with pytest.raises(EditRejected) as raised:
        run(PLAN, ops_of(make_room("it_3", start_time="16:30", title="Other")), REQ)
    assert raised.value.errors == [
        "update_item: it_3 only moves to make room, change nothing but its start_time and end_time"
    ]


def test_asked_update_of_only_times_is_also_a_retime():
    op = UpdateItem(op="update_item", item_id="it_3", changes=ItemChanges(start_time="17:00"))
    assert run(PLAN, ops_of(op), REQ).changed[0].kind == "retime_item"


def test_retimed_item_moves_into_time_order():
    result = run(PLAN, ops_of(make_room("it_3", start_time="19:30", end_time="20:30")), REQ)
    assert [i.id for i in result.plan.days[0].items] == ["it_1", "it_2", "it_4", "it_3"]


def test_giving_a_time_to_an_untimed_item_says_it_had_none():
    day = PLAN.days[0]
    untimed = day.items[2].model_copy(update={"start_time": None, "end_time": None})
    items = (*day.items[:2], untimed, day.items[3])
    plan = PLAN.model_copy(
        update={"days": (day.model_copy(update={"items": items}), *PLAN.days[1:])}
    )
    change = run(plan, ops_of(make_room("it_3", start_time="16:00")), REQ).changed[0]
    assert (change.old_slot, change.new_slot) == ("--:--", "16:00")


def test_replaced_place_that_moves_keeps_its_own_old_price():
    changes = ItemChanges(title="Quán mới", start_time="21:30", end_time="22:00")
    result = run(PLAN, ops_of(UpdateItem(op="update_item", item_id="it_2", changes=changes)), REQ)
    assert [i.id for i in result.plan.days[0].items][-1] == "it_2"
    assert result.kept_prices == (KeptPrice("Quán mới", Decimal(120000), "VND", "person"),)


def test_update_item_cannot_set_a_malformed_time():
    with pytest.raises(ValidationError):
        ItemChanges(start_time="9am")


def test_add_item_goes_in_time_order_with_a_fresh_id():
    new = PlanItem(title="Cà phê Tùng", category="food", start_time="10:00", end_time="11:00")
    result = run(PLAN, ops_of(AddItem(op="add_item", date=date(2026, 12, 21), item=new)), REQ)
    items = result.plan.days[1].items
    assert [i.id for i in items] == ["it_5", "it_6", "it_17", "it_7", "it_8", "it_9"]
    assert result.changed == [Change("add_item", title="Cà phê Tùng", day=date(2026, 12, 21))]


def test_new_items_get_fresh_ids_that_do_not_collide():
    spoof = PlanItem(
        id="it_1", title="Spoof", category="food", option_id="tr_1", start_time="10:00"
    )
    ops = (
        AddItem(op="add_item", date=date(2026, 12, 21), item=spoof),
        AddItem(op="add_item", date=date(2026, 12, 22), item=spoof),
    )
    result = run(PLAN, ops_of(*ops), REQ)
    ids = [i.id for i in all_items(result.plan)]
    assert len(ids) == len(set(ids)) == len(all_items(PLAN)) + 2
    assert item_of(result.plan, "it_17").option_id is None
    assert item_of(result.plan, "it_1") == item_of(PLAN, "it_1")


def test_add_item_outside_the_trip_is_rejected():
    new = PlanItem(title="x", category="food", start_time="10:00")
    with pytest.raises(EditRejected) as raised:
        run(PLAN, (AddItem(op="add_item", date=date(2026, 12, 30), item=new),), REQ)
    assert "outside the trip" in raised.value.errors[0]


def test_add_item_without_a_start_time_is_rejected():
    new = PlanItem(title="Cà phê", category="food")
    with pytest.raises(EditRejected) as raised:
        run(PLAN, ops_of(AddItem(op="add_item", date=date(2026, 12, 20), item=new)), REQ)
    assert raised.value.errors == ["add_item: give the new item a start_time"]


def test_move_item_to_another_day_keeps_its_id_and_orders_by_time():
    op = MoveItem(
        op="move_item",
        item_id="it_13",
        date=date(2026, 12, 21),
        start_time="10:00",
        end_time="11:00",
    )
    result = run(PLAN, ops_of(op), REQ)
    assert [i.id for i in result.plan.days[1].items] == [
        "it_5",
        "it_6",
        "it_13",
        "it_7",
        "it_8",
        "it_9",
    ]
    assert "it_13" not in [i.id for i in result.plan.days[2].items]
    assert item_of(result.plan, "it_13").start_time == "10:00"


def test_move_item_without_times_keeps_its_times():
    op = MoveItem(op="move_item", item_id="it_9", date=date(2026, 12, 22))
    result = run(PLAN, ops_of(op), REQ)
    assert item_of(result.plan, "it_9").start_time == "19:00"
    assert [i.id for i in result.plan.days[2].items][-1] == "it_9"


def test_choose_transport_option_swaps_linked_item_and_flags():
    result = run(
        PLAN, ops_of(ChooseTransportOption(op="choose_transport_option", option_id="tr_2")), REQ
    )
    assert [(o.id, o.chosen) for o in result.plan.transport_options if o.leg == "outbound"] == [
        ("tr_1", False),
        ("tr_2", True),
    ]
    linked = result.plan.days[0].items[0]
    assert (linked.id, linked.option_id, linked.transport_mode) == ("it_1", "tr_2", "flight")
    assert (linked.price_per_person, linked.price_basis) == (Decimal(1500000), "estimate")
    assert [i.id for i in result.plan.days[0].items] == ["it_1", "it_2", "it_3", "it_4"]
    assert result.changed == [Change("choose_option", title="Vietjet SGN - DLI", leg="outbound")]
    assert check_plan(result.plan, REQ, DALAT_SOURCE_IDS).errors == []


def test_choose_transport_option_leaves_the_other_leg_alone():
    result = run(
        PLAN, ops_of(ChooseTransportOption(op="choose_transport_option", option_id="tr_4")), REQ
    )
    assert result.plan.days[0] == PLAN.days[0]
    assert result.plan.days[3].items[-1].option_id == "tr_4"
    assert option_of(result.plan, "tr_3").chosen is False


def test_choosing_an_unknown_option_is_rejected():
    with pytest.raises(EditRejected):
        run(
            PLAN,
            ops_of(ChooseTransportOption(op="choose_transport_option", option_id="tr_77")),
            REQ,
        )


def test_add_transport_option_chooses_it_whatever_the_choose_flag():
    for choose in (True, False):
        result = run(
            PLAN,
            ops_of(AddTransportOption(op="add_transport_option", option=flight(), choose=choose)),
            REQ,
        )
        assert option_of(result.plan, "tr_6").chosen is True
        linked = [i for i in all_items(result.plan) if i.option_id]
        assert sorted(i.option_id or "" for i in linked) == ["tr_3", "tr_6"]
        assert result.plan.days[0].items[0].start_time == "09:00"
        assert result.plan.days[0].items[0].id == "it_1"
        assert result.changed == [Change("choose_option", title="Bamboo SGN - DLI", leg="outbound")]


def test_add_transport_option_ignores_a_chosen_flag_and_id_from_the_model():
    option = flight().model_copy(update={"chosen": False, "id": "tr_1"})
    result = run(PLAN, ops_of(AddTransportOption(op="add_transport_option", option=option)), REQ)
    assert option_of(result.plan, "tr_6").chosen is True
    assert not any(o.id == "tr_1" for o in result.plan.transport_options)


def test_choosing_an_option_adds_the_linked_item_when_it_is_missing():
    plan = PLAN.model_copy(
        update={
            "days": (
                PLAN.days[0].model_copy(update={"items": PLAN.days[0].items[1:]}),
                *PLAN.days[1:],
            )
        }
    )
    result = run(
        plan, ops_of(ChooseTransportOption(op="choose_transport_option", option_id="tr_2")), REQ
    )
    first = result.plan.days[0].items[0]
    assert (first.option_id, first.id) == ("tr_2", "it_17")


def test_removing_a_transport_option_item_is_rejected():
    with pytest.raises(EditRejected) as raised:
        run(PLAN, ops_of(RemoveItem(op="remove_item", item_id="it_1")), REQ)
    assert "stands for a ticket" in raised.value.errors[0]


def test_set_accommodation_by_id_unchooses_the_other():
    result = run(
        PLAN, ops_of(SetAccommodation(op="set_accommodation", accommodation_id="ac_2")), REQ
    )
    assert [(a.id, a.chosen) for a in result.plan.accommodation] == [
        ("ac_1", False),
        ("ac_2", True),
    ]
    assert result.changed == [Change("set_accommodation", title="Pine Hill Homestay")]


def test_set_accommodation_with_a_new_stay_replaces_the_others_and_is_chosen():
    stay = Accommodation(
        name="Hotel Mới",
        check_in=date(2026, 12, 20),
        check_out=date(2026, 12, 23),
        price_per_night=Decimal(800000),
    )
    result = run(PLAN, ops_of(SetAccommodation(op="set_accommodation", accommodation=stay)), REQ)
    assert [(a.id, a.chosen) for a in result.plan.accommodation] == [("ac_3", True)]


def test_set_accommodation_needs_exactly_one_of_id_and_stay():
    with pytest.raises(ValidationError):
        SetAccommodation(op="set_accommodation")
    with pytest.raises(EditRejected):
        run(PLAN, ops_of(SetAccommodation(op="set_accommodation", accommodation_id="ac_9")), REQ)


def test_set_accommodation_outside_the_trip_is_rejected():
    stay = Accommodation(
        name="Hotel",
        check_in=date(2026, 12, 19),
        check_out=date(2026, 12, 23),
        price_per_night=Decimal(1),
    )
    with pytest.raises(EditRejected):
        run(PLAN, ops_of(SetAccommodation(op="set_accommodation", accommodation=stay)), REQ)


def test_replace_day_swaps_items_and_keeps_the_linked_transport_item():
    items = (
        PlanItem(title="Cà phê", category="food", start_time="09:00"),
        PlanItem(id="it_99", title="Ăn tối", category="food", start_time="19:00"),
    )
    result = run(
        PLAN, ops_of(ReplaceDay(op="replace_day", date=date(2026, 12, 23), items=items)), REQ
    )
    last = result.plan.days[3].items
    assert [(i.id, i.title) for i in last] == [
        ("it_17", "Cà phê"),
        ("it_16", last[1].title),
        ("it_18", "Ăn tối"),
    ]
    assert last[1].option_id == "tr_3"
    assert result.plan.days[:3] == PLAN.days[:3]
    assert check_plan(result.plan, REQ, DALAT_SOURCE_IDS).errors == []


def test_replace_day_keeps_the_ids_of_items_that_stay():
    kept = PLAN.days[1].items[0]
    result = run(
        PLAN, ops_of(ReplaceDay(op="replace_day", date=date(2026, 12, 21), items=(kept, kept))), REQ
    )
    assert [i.id for i in result.plan.days[1].items] == ["it_5", "it_17"]


def test_update_checklist_keeps_known_ids_and_assigns_new_ones():
    entries = (
        PLAN.checklist[1].model_copy(update={"done": True}),
        ChecklistItem(id="ck_50", label="Mang ô"),
    )
    result = run(PLAN, ops_of(UpdateChecklist(op="update_checklist", items=entries)), REQ)
    assert [(c.id, c.label, c.done) for c in result.plan.checklist] == [
        ("ck_2", "Thuê xe máy hai ngày", True),
        ("ck_3", "Mang ô", False),
    ]


def test_checklist_rewritten_as_it_was_is_no_change():
    result = run(PLAN, edit(UpdateChecklist(op="update_checklist", items=PLAN.checklist)), REQ)
    assert result.changed == [] and result.plan.checklist == PLAN.checklist


def test_checklist_rewritten_without_ids_is_no_change():
    entries = tuple(c.model_copy(update={"id": ""}) for c in PLAN.checklist)
    result = run(PLAN, edit(UpdateChecklist(op="update_checklist", items=entries)), REQ)
    assert result.changed == [] and result.plan.checklist == PLAN.checklist


def test_update_to_the_same_values_is_no_change():
    old = item_of(PLAN, "it_3")
    op = UpdateItem(
        op="update_item", item_id="it_3", changes=ItemChanges(start_time=old.start_time)
    )
    assert run(PLAN, edit(op), REQ).changed == []


def test_apply_edit_does_not_mutate_input_plan():
    snapshot = PLAN.model_dump()
    ops = (
        RemoveItem(op="remove_item", item_id="it_8"),
        ChooseTransportOption(op="choose_transport_option", option_id="tr_2"),
        SetAccommodation(op="set_accommodation", accommodation_id="ac_2"),
    )
    run(PLAN, ops_of(*ops), REQ)
    assert PLAN.model_dump() == snapshot


def test_ops_run_in_order_so_an_added_item_can_be_updated_by_a_later_op():
    new = PlanItem(title="Mới", category="food", start_time="10:00")
    ops = (
        AddItem(op="add_item", date=date(2026, 12, 21), item=new),
        UpdateItem(op="update_item", item_id="it_17", changes=ItemChanges(title="Mới hơn")),
    )
    result = run(PLAN, ops_of(*ops), REQ)
    assert item_of(result.plan, "it_17").title == "Mới hơn"


def test_abroad_choose_return_option_keeps_the_plan_valid():
    plan, request = bangkok_plan(), bangkok_request()
    result = run(
        plan, ops_of(ChooseTransportOption(op="choose_transport_option", option_id="tr_4")), request
    )
    last = result.plan.days[-1].items[-1]
    assert (last.option_id, last.price_currency, last.start_time) == ("tr_4", "VND", "20:00")
    assert check_plan(result.plan, request, BANGKOK_SOURCE_IDS).errors == []


def test_plan_edit_needs_one_to_twenty_ops():
    with pytest.raises(ValidationError):
        PlanEdit(ops=(), explanation="x")
    ops = tuple(RemoveItem(op="remove_item", item_id=f"it_{n}") for n in range(21))
    with pytest.raises(ValidationError):
        PlanEdit(ops=ops, explanation="x")


def test_plan_edit_parses_from_model_json_by_op_name():
    parsed = PlanEdit.model_validate_json(
        '{"ops": [{"op": "remove_item", "item_id": "it_8"}, '
        '{"op": "update_checklist", "items": []}], "explanation": "ok"}'
    )
    assert [type(o).__name__ for o in parsed.ops] == ["RemoveItem", "UpdateChecklist"]
    assert "oneOf" in str(PlanEdit.model_json_schema())


def test_added_transport_option_replaces_its_leg():
    result = run(PLAN, ops_of(AddTransportOption(op="add_transport_option", option=flight())), REQ)
    outbound = [o for o in result.plan.transport_options if o.leg == "outbound"]
    assert [(o.id, o.chosen) for o in outbound] == [("tr_6", True)]
    assert [i.option_id for i in result.plan.days[0].items if i.option_id] == ["tr_6"]
    assert option_of(result.plan, "tr_3").chosen is True


def test_new_stay_replaces_the_old_one():
    stay = Accommodation(
        name="Hotel Mới",
        check_in=date(2026, 12, 20),
        check_out=date(2026, 12, 23),
        price_per_night=Decimal(800000),
    )
    result = run(PLAN, ops_of(SetAccommodation(op="set_accommodation", accommodation=stay)), REQ)
    assert [(a.name, a.chosen) for a in result.plan.accommodation] == [("Hotel Mới", True)]


def test_update_item_of_a_transport_option_cannot_change_its_time_or_price():
    for changes in (
        ItemChanges(start_time="10:00"),
        ItemChanges(price_per_person=Decimal(1)),
        ItemChanges(transport_mode="bus"),
    ):
        with pytest.raises(EditRejected) as raised:
            run(PLAN, ops_of(UpdateItem(op="update_item", item_id="it_1", changes=changes)), REQ)
        assert "stands for a ticket" in raised.value.errors[0]


def test_update_item_of_a_transport_option_may_change_its_note():
    changes = ItemChanges(note="gate B")
    result = run(PLAN, ops_of(UpdateItem(op="update_item", item_id="it_1", changes=changes)), REQ)
    assert item_of(result.plan, "it_1").note == "gate B"


# The operation that changes one thing about an option and keeps the rest
def retime(option_id: str, **changes: Any) -> dict[str, Any]:
    return {"op": "update_transport_option", "option_id": option_id, "changes": changes}


def test_changing_a_departure_time_keeps_the_rest_and_moves_the_linked_item():
    before = next(o for o in PLAN.transport_options if o.leg == "outbound" and o.chosen)
    plan = run(PLAN, ops_of(retime(before.id, depart_time="05:30")), REQ).plan
    after = option_of(plan, before.id)
    assert after.depart == f"{REQ.start_date.isoformat()}T05:30"
    assert after.price_per_person == before.price_per_person
    item = next(i for i in all_items(plan) if i.option_id == before.id)
    assert item.start_time == "05:30"


def test_changing_an_unchosen_option_does_not_choose_it():
    other = next(o for o in PLAN.transport_options if o.leg == "outbound" and not o.chosen)
    plan = run(PLAN, ops_of(retime(other.id, depart_time="09:00")), REQ).plan
    assert option_of(plan, other.id).chosen is False
    assert not any(i.option_id == other.id for i in all_items(plan))


def test_a_local_option_has_no_departure_time():
    local = next(o for o in PLAN.transport_options if o.leg == "local")
    with pytest.raises(EditRejected):
        run(PLAN, ops_of(retime(local.id, depart_time="09:00")), REQ)


DAY2 = EditScope(days=frozenset({date(2026, 12, 21)}))


@pytest.mark.parametrize(
    "op",
    [
        RemoveItem(op="remove_item", item_id="it_3"),
        UpdateItem(op="update_item", item_id="it_3", changes=ItemChanges(note="x")),
        MoveItem(op="move_item", item_id="it_6", date=date(2026, 12, 22)),
        MoveItem(op="move_item", item_id="it_3", date=date(2026, 12, 21)),
        ReplaceDay(op="replace_day", date=date(2026, 12, 22), items=()),
        UpdateChecklist(op="update_checklist", items=()),
    ],
)
def test_operations_outside_the_scope_are_rejected(op: Any):
    with pytest.raises(EditRejected) as raised:
        apply_edit(PLAN, edit(op), REQ, DAY2)
    assert "you may change" in raised.value.errors[0] or "not part of" in raised.value.errors[0]


def test_other_days_are_untouched():
    got = apply_edit(PLAN, edit(RemoveItem(op="remove_item", item_id="it_7")), REQ, DAY2).plan
    assert [got.days[n] for n in (0, 2, 3)] == [PLAN.days[n] for n in (0, 2, 3)]


def test_replaced_sight_keeps_its_price_as_an_estimate():
    op = UpdateItem(op="update_item", item_id="it_6", changes=ItemChanges(title="Thác Voi"))
    got = apply_edit(PLAN, edit(op), REQ, DAY2)
    item = item_of(got.plan, "it_6")
    assert (item.price_per_person, item.price_basis, item.source_id) == (100000, "estimate", None)
    assert got.kept_prices == (KeptPrice("Thác Voi", Decimal(100000), "VND", "person"),)


def test_replaced_sight_with_a_price_leaves_no_note():
    changes = ItemChanges(title="Thác Voi", price_per_person=Decimal(200000))
    op = UpdateItem(op="update_item", item_id="it_6", changes=changes)
    assert apply_edit(PLAN, edit(op), REQ, DAY2).kept_prices == ()


def test_update_that_keeps_the_place_keeps_its_source():
    op = UpdateItem(op="update_item", item_id="it_6", changes=ItemChanges(start_time="09:30"))
    got = apply_edit(PLAN, edit(op), REQ, DAY2)
    assert item_of(got.plan, "it_6").price_basis == "source" and got.kept_prices == ()


def test_a_day_that_must_be_filled_cannot_stay_empty():
    extra = date(2026, 12, 24)
    plan = PLAN.model_copy(update={"days": (*PLAN.days, Day(date=extra))})
    request = dalat_request(end_date=extra.isoformat())
    scope = EditScope(days=DAY2.days | {extra}, must_fill=frozenset({extra}))
    op = RemoveItem(op="remove_item", item_id="it_7")
    with pytest.raises(EditRejected) as raised:
        apply_edit(plan, edit(op), request, scope)
    assert raised.value.errors == ["days: 2026-12-24 is empty, add at least one item"]


def test_visitor_price_abroad_is_vnd_and_cites_no_source():
    plan = bangkok_plan()
    item = next(i for i in all_items(plan) if i.price_currency == "THB" and not i.option_id)
    changes = ItemChanges(price_per_person=Decimal(200000), price_basis="visitor")
    op = UpdateItem(op="update_item", item_id=item.id, changes=changes)
    got = item_of(run(plan, edit(op), bangkok_request()).plan, item.id)
    assert (got.price_per_person, got.price_currency, got.source_id) == (200000, "VND", None)
    baht = op.model_copy(update={"changes": changes.model_copy(update={"price_currency": "THB"})})
    assert item_of(run(plan, edit(baht), bangkok_request()).plan, item.id).price_currency == "THB"
