"""Edits to a plan as a short list of operations, validated and applied by code, and the day a message
means when it only names a place."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Annotated, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from domain.plan import (
    Accommodation,
    Category,
    ChecklistItem,
    ItemStatus,
    Leg,
    Money,
    Plan,
    PlanItem,
    PriceBasis,
    TimeOfDay,
    TransportOption,
    assign_ids,
    next_id,
    transport_item,
)
from domain.trip_request import TransportMode, TripRequest
from utils.text import fold_place

# Words a message must share with an item's name to mean its day
MIN_SHARED_WORDS = 2

MAX_OPS = 20


# The only fields an item that makes room for another may change
TIME_FIELDS = frozenset({"start_time", "end_time"})


# Base of every edit model: immutable
class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True)


# Why an edit cannot be applied, as short sentences for the model to repair
class EditRejected(Exception):
    def __init__(self, errors: Sequence[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = list(errors)


# Fields of a transport item that its option owns; changing them needs a new option
LINKED_ITEM_FIELDS = frozenset(
    {
        "start_time",
        "end_time",
        "price_per_person",
        "price_currency",
        "price_basis",
        "transport_mode",
    }
)


# Item fields an edit may change: null means unchanged, and text is cleared with ""
class ItemChanges(_Frozen):
    start_time: TimeOfDay | None = None
    end_time: TimeOfDay | None = None
    title: str | None = Field(default=None, min_length=1)
    description: str | None = None
    location: str | None = None
    category: Category | None = None
    transport_mode: TransportMode | None = None
    price_per_person: Money | None = None
    price_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    price_basis: PriceBasis | None = None
    source_id: int | None = None
    status: ItemStatus | None = None
    note: str | None = None


class AddItem(_Frozen):
    op: Literal["add_item"]
    date: date
    item: PlanItem


class UpdateItem(_Frozen):
    op: Literal["update_item"]
    item_id: str
    reason: Literal["asked", "make_room"] = Field(
        default="asked",
        description="make_room when the visitor did not mention this item and it only moves out "
        "of the way",
    )
    changes: ItemChanges


class RemoveItem(_Frozen):
    op: Literal["remove_item"]
    item_id: str


# Move an item to another day or time; a null time stays as it is
class MoveItem(_Frozen):
    op: Literal["move_item"]
    item_id: str
    date: date
    start_time: TimeOfDay | None = None
    end_time: TimeOfDay | None = None


# Choose a listed stay by id, or add a new one and choose it
class SetAccommodation(_Frozen):
    op: Literal["set_accommodation"]
    accommodation_id: str | None = None
    accommodation: Accommodation | None = None

    # Exactly one of the two is set
    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if (self.accommodation_id is None) == (self.accommodation is None):
            raise ValueError("set exactly one of accommodation_id and accommodation")
        return self


class ChooseTransportOption(_Frozen):
    op: Literal["choose_transport_option"]
    option_id: str


# Option fields an edit may change: null means unchanged; a departure's date comes from the leg
class OptionChanges(_Frozen):
    depart_time: TimeOfDay | None = None
    mode: TransportMode | None = None
    summary: str | None = Field(default=None, min_length=1)
    duration_minutes: int | None = Field(default=None, ge=0)
    price_per_person: Money | None = None
    price_currency: str | None = Field(default=None, pattern=r"^[A-Z]{3}$")
    price_basis: PriceBasis | None = None


class UpdateTransportOption(_Frozen):
    op: Literal["update_transport_option"]
    option_id: str
    changes: OptionChanges


# Replace the options of the option's leg with this one; choose is kept for old answers and ignored
class AddTransportOption(_Frozen):
    op: Literal["add_transport_option"]
    option: TransportOption
    choose: bool = False


class ReplaceDay(_Frozen):
    op: Literal["replace_day"]
    date: date
    items: tuple[PlanItem, ...]


class UpdateChecklist(_Frozen):
    op: Literal["update_checklist"]
    items: tuple[ChecklistItem, ...]


EditOp = Annotated[
    AddItem
    | UpdateItem
    | RemoveItem
    | MoveItem
    | SetAccommodation
    | ChooseTransportOption
    | UpdateTransportOption
    | AddTransportOption
    | ReplaceDay
    | UpdateChecklist,
    Field(discriminator="op"),
]
# The operations the model may send; tickets and stays are changed by domain.trip_edits only
DayOp = Annotated[
    AddItem | UpdateItem | RemoveItem | MoveItem | ReplaceDay | UpdateChecklist,
    Field(discriminator="op"),
]


# What the model asks for: 1 to 20 operations and a short explanation for the visitor
class PlanEdit(_Frozen):
    ops: tuple[DayOp, ...] = Field(min_length=1, max_length=MAX_OPS)
    explanation: str


ChangeKind = Literal[
    "add_item",
    "update_item",
    "retime_item",
    "remove_item",
    "move_item",
    "set_accommodation",
    "choose_option",
    "update_option",
    "replace_day",
    "update_checklist",
    "update_request",
    "set_travelers",
    "set_dates",
    "remove_days",
]


# What one operation changed, without wording: the chat reply words it in the visitor's language
@dataclass(frozen=True)
class Change:
    kind: ChangeKind
    title: str = ""
    day: date | None = None
    leg: Leg | None = None
    count: int = 0
    fields: tuple[str, ...] = ()
    old: int = 0
    rooms: int = 0
    until: date | None = None
    # "HH:MM-HH:MM", or "HH:MM" for an item without an end time
    old_slot: str = ""
    new_slot: str = ""


# A price that outlived the thing it was for, so the reply can ask for the new one; 0 is no price
@dataclass(frozen=True)
class KeptPrice:
    title: str
    amount: Decimal
    currency: str
    unit: Literal["person", "night"]


# What an edit may touch: these days, the checklist or not, and the days it may not leave empty
@dataclass(frozen=True)
class EditScope:
    days: frozenset[date]
    checklist: bool = False
    must_fill: frozenset[date] = frozenset()


# The edited plan, one change per operation that made a difference, and the prices kept for a replaced place
@dataclass(frozen=True)
class EditResult:
    plan: Plan
    changed: list[Change]
    kept_prices: tuple[KeptPrice, ...] = ()


# Apply the edit to a copy of the plan; raise EditRejected with every problem found, such as an
# operation outside the scope
def apply_edit(plan: Plan, edit: PlanEdit, request: TripRequest, scope: EditScope) -> EditResult:
    errors: list[str] = []
    changed: list[Change] = []
    kept: list[KeptPrice] = []
    for op in edit.ops:
        try:
            _check_scope(plan, op, scope)
            before = plan
            plan, change = apply_op(plan, op, request)
        except EditRejected as rejected:
            errors += rejected.errors
        except ValidationError as invalid:
            errors += [
                f"{op.op}: {e['loc'][0] if e['loc'] else 'value'} {e['msg']}"
                for e in invalid.errors()
            ]
        else:
            # An operation that left things as they were is not a change
            if _same_content(before, plan):
                plan = before
                continue
            changed.append(change)
            if isinstance(op, UpdateItem):
                day, pos = _find_item(before, op.item_id, op.op)
                old = before.days[day].items[pos]
                # A new start time may have moved the item within its day
                day, pos = _find_item(plan, op.item_id, op.op)
                new = plan.days[day].items[pos]
                if _takes_old_price(old, op.changes) and old.price_per_person > 0:
                    kept.append(
                        KeptPrice(new.title, new.price_per_person, new.price_currency, "person")
                    )
    errors += [
        f"days: {day.date.isoformat()} is empty, add at least one item"
        for day in plan.days
        if day.date in scope.must_fill and all(i.option_id for i in day.items)
    ]
    if errors:
        raise EditRejected(errors)
    return EditResult(assign_ids(plan), changed, tuple(kept))


# Apply one operation and describe it
def apply_op(plan: Plan, op: EditOp, request: TripRequest) -> tuple[Plan, Change]:
    match op:
        case AddItem():
            if op.item.start_time is None:
                raise EditRejected(["add_item: give the new item a start_time"])
            day = _day_index(plan, request, op.date, op.op)
            item = op.item.model_copy(update={"id": next_id(plan, "it"), "option_id": None})
            plan = _set_items(plan, day, insert_sorted(plan.days[day].items, item))
            return plan, Change("add_item", title=item.title, day=op.date)

        case UpdateItem():
            day, pos = _find_item(plan, op.item_id, op.op)
            old = plan.days[day].items[pos]
            fields = op.changes.model_dump(exclude_none=True)
            only_times = TIME_FIELDS.issuperset(fields)
            if op.reason == "make_room" and not only_times:
                raise EditRejected(
                    [
                        f"update_item: {old.id} only moves to make room, change nothing but its "
                        "start_time and end_time"
                    ]
                )
            if old.option_id and not LINKED_ITEM_FIELDS.isdisjoint(fields):
                raise EditRejected(
                    [
                        f"update_item: {old.id} stands for a ticket, its time and price "
                        "cannot change here"
                    ]
                )
            # Another place in the same slot keeps the old price, which no source backs any more
            if _takes_old_price(old, op.changes):
                fields |= {"price_basis": "estimate", "source_id": None}
            # The visitor speaks in VND unless the model names a currency, and is the only source
            if op.changes.price_per_person is not None and op.changes.price_basis == "visitor":
                fields = {"price_currency": "VND", **fields, "source_id": None}
            new = PlanItem.model_validate({**old.model_dump(), **fields})
            if new.start_time == old.start_time:
                plan = _swap_item(plan, day, pos, new)
            else:
                others = _without(plan.days[day].items, pos)
                plan = _set_items(plan, day, insert_sorted(others, new))
            if fields and only_times:
                return plan, Change(
                    "retime_item", title=new.title, old_slot=_slot(old), new_slot=_slot(new)
                )
            return plan, Change("update_item", title=new.title)

        case RemoveItem():
            day, pos = _find_item(plan, op.item_id, op.op)
            old = plan.days[day].items[pos]
            if old.option_id:
                raise EditRejected(
                    [f"remove_item: {old.id} stands for a ticket, leave it in place"]
                )
            plan = _set_items(plan, day, _without(plan.days[day].items, pos))
            return plan, Change("remove_item", title=old.title)

        case MoveItem():
            target = _day_index(plan, request, op.date, op.op)
            day, pos = _find_item(plan, op.item_id, op.op)
            item = plan.days[day].items[pos]
            times = {
                k: v for k, v in (("start_time", op.start_time), ("end_time", op.end_time)) if v
            }
            item = PlanItem.model_validate({**item.model_dump(), **times})
            plan = _set_items(plan, day, _without(plan.days[day].items, pos))
            plan = _set_items(plan, target, insert_sorted(plan.days[target].items, item))
            return plan, Change("move_item", title=item.title, day=op.date)

        case SetAccommodation():
            return _set_accommodation(plan, op, request)

        case ChooseTransportOption():
            return _choose_option(plan, op.option_id, request, op.op)

        case UpdateTransportOption():
            return _update_option(plan, op, request)

        case AddTransportOption():
            option = op.option.model_copy(update={"id": next_id(plan, "tr"), "chosen": False})
            plan = plan.model_copy(update={"transport_options": (*plan.transport_options, option)})
            # Choosing first swaps the leg's linked item; then the leg's other options go
            plan, change = _choose_option(plan, option.id, request, op.op)
            kept = tuple(
                o for o in plan.transport_options if o.leg != option.leg or o.id == option.id
            )
            return plan.model_copy(update={"transport_options": kept}), change

        case ReplaceDay():
            return _replace_day(plan, op, request)

        case UpdateChecklist():
            known = {c.id for c in plan.checklist}
            entries = _keep_known_ids(op.items, known)
            plan = plan.model_copy(update={"checklist": entries})
            return plan, Change("update_checklist", count=len(entries))


# Reject an operation that touches a day or the checklist outside the scope
def _check_scope(plan: Plan, op: DayOp, scope: EditScope) -> None:
    if isinstance(op, UpdateChecklist):
        if not scope.checklist:
            raise EditRejected(["update_checklist: the checklist is not part of this request"])
        return
    touched = [op.date] if isinstance(op, AddItem | MoveItem | ReplaceDay) else []
    if isinstance(op, UpdateItem | RemoveItem | MoveItem):
        touched.append(plan.days[_find_item(plan, op.item_id, op.op)[0]].date)
    outside = [when for when in touched if when not in scope.days]
    if outside:
        raise EditRejected(
            [f"{op.op}: {when.isoformat()} is not a day you may change" for when in outside]
        )


# Whether two plans hold the same; the model may rewrite a checklist without its ids
def _same_content(before: Plan, after: Plan) -> bool:
    old, new = (
        p.model_copy(
            update={"checklist": tuple(c.model_copy(update={"id": ""}) for c in p.checklist)}
        )
        for p in (before, after)
    )
    return old == new


# When an item takes place: "HH:MM-HH:MM", or "HH:MM" without an end time; "--:--" is no start time
def _slot(item: PlanItem) -> str:
    start = item.start_time or "--:--"
    return f"{start}-{item.end_time}" if item.end_time else start


# Whether the changes put another place in an item without saying what it costs
def _takes_old_price(item: PlanItem, changes: ItemChanges) -> bool:
    moved = (changes.title or item.title) != item.title or (
        changes.location is not None and changes.location != item.location
    )
    return moved and changes.price_per_person is None and not item.option_id


# Index of the plan's day for a date, rejecting dates outside the trip or without a day
def _day_index(plan: Plan, request: TripRequest, when: date, op: str) -> int:
    if not request.start_date <= when <= request.end_date:
        raise EditRejected(
            [
                f"{op}: {when.isoformat()} is outside the trip "
                f"({request.start_date.isoformat()} to {request.end_date.isoformat()})"
            ]
        )
    for index, day in enumerate(plan.days):
        if day.date == when:
            return index
    raise EditRejected([f"{op}: the plan has no day for {when.isoformat()}"])


# Day and position of an item id
def _find_item(plan: Plan, item_id: str, op: str) -> tuple[int, int]:
    for d, day in enumerate(plan.days):
        for p, item in enumerate(day.items):
            if item.id == item_id:
                return d, p
    raise EditRejected([f"{op}: unknown item id {item_id}"])


# The plan with one day's items replaced
def _set_items(plan: Plan, index: int, items: tuple[PlanItem, ...]) -> Plan:
    days = list(plan.days)
    days[index] = days[index].model_copy(update={"items": items})
    return plan.model_copy(update={"days": tuple(days)})


# The items without the one at a position
def _without(items: tuple[PlanItem, ...], pos: int) -> tuple[PlanItem, ...]:
    return items[:pos] + items[pos + 1 :]


# The plan with the item at a position replaced
def _swap_item(plan: Plan, day: int, pos: int, item: PlanItem) -> Plan:
    items = plan.days[day].items
    return _set_items(plan, day, (*items[:pos], item, *items[pos + 1 :]))


# Insert an item by start time after equal ones; an item without a start time goes last
def insert_sorted(items: tuple[PlanItem, ...], item: PlanItem) -> tuple[PlanItem, ...]:
    if item.start_time is not None:
        for pos, other in enumerate(items):
            if other.start_time is not None and other.start_time > item.start_time:
                return (*items[:pos], item, *items[pos:])
    return (*items, item)


# Keep an id only when it exists already and appears once; others get a fresh one later
def _keep_known_ids[E: (PlanItem, ChecklistItem)](
    entries: Sequence[E], known: set[str]
) -> tuple[E, ...]:
    seen: set[str] = set()
    kept: list[E] = []
    for entry in entries:
        if entry.id in known and entry.id not in seen:
            seen.add(entry.id)
            kept.append(entry)
        else:
            kept.append(entry.model_copy(update={"id": ""}))
    return tuple(kept)


# Choose a listed stay, or replace all stays with a new one; only one stays chosen
def _set_accommodation(
    plan: Plan, op: SetAccommodation, request: TripRequest
) -> tuple[Plan, Change]:
    stays = plan.accommodation
    if op.accommodation_id is not None:
        if op.accommodation_id not in {a.id for a in stays}:
            raise EditRejected(
                [f"set_accommodation: unknown accommodation id {op.accommodation_id}"]
            )
        chosen_id = op.accommodation_id
    else:
        new = op.accommodation
        assert new is not None  # the model validator guarantees one of the two
        if new.check_in < request.start_date or new.check_out > request.end_date:
            raise EditRejected(["set_accommodation: the stay must lie inside the trip dates"])
        chosen_id = next_id(plan, "ac")
        stays = (new.model_copy(update={"id": chosen_id}),)
    stays = tuple(a.model_copy(update={"chosen": a.id == chosen_id}) for a in stays)
    name = next(a.name for a in stays if a.id == chosen_id)
    return plan.model_copy(update={"accommodation": stays}), Change("set_accommodation", title=name)


# Change fields of one option; a chosen one also rewrites the itinerary item that stands for it
def _update_option(
    plan: Plan, op: UpdateTransportOption, request: TripRequest
) -> tuple[Plan, Change]:
    old = next((o for o in plan.transport_options if o.id == op.option_id), None)
    if old is None:
        raise EditRejected([f"{op.op}: unknown transport option id {op.option_id}"])
    fields = op.changes.model_dump(exclude_none=True)
    time = fields.pop("depart_time", None)
    if time is not None:
        if old.leg == "local":
            raise EditRejected([f"{op.op}: a local option has no departure time"])
        day = request.start_date if old.leg == "outbound" else request.end_date
        fields["depart"] = f"{day.isoformat()}T{time}"
    new = TransportOption.model_validate({**old.model_dump(), **fields})
    options = tuple(new if o.id == new.id else o for o in plan.transport_options)
    plan = plan.model_copy(update={"transport_options": options})
    if new.chosen:
        plan, _ = _choose_option(plan, new.id, request, op.op)
    return plan, Change("update_option", title=new.summary, leg=new.leg)


# Choose an option and swap the itinerary item that stands for the leg's chosen option
def _choose_option(
    plan: Plan, option_id: str, request: TripRequest, op: str
) -> tuple[Plan, Change]:
    option = next((o for o in plan.transport_options if o.id == option_id), None)
    if option is None:
        raise EditRejected([f"{op}: unknown transport option id {option_id}"])
    others = {o.id for o in plan.transport_options if o.leg == option.leg and o.id != option_id}
    options = tuple(
        o.model_copy(update={"chosen": o.id == option_id}) if o.leg == option.leg else o
        for o in plan.transport_options
    )
    plan = plan.model_copy(update={"transport_options": options})
    change = Change("choose_option", title=option.summary, leg=option.leg)
    if option.leg == "local":
        return plan, change

    when = request.start_date if option.leg == "outbound" else request.end_date
    target = _day_index(plan, request, when, op)
    for d, day in enumerate(plan.days):
        for p, item in enumerate(day.items):
            if item.option_id in others | {option_id}:
                new = transport_item(option, day.date).model_copy(update={"id": item.id})
                # The same ticket at another price or time is still the visitor's booking
                if item.option_id == option_id and item.transport_mode == option.mode:
                    same = ("status", "note", "location", "getting_there")
                    new = new.model_copy(update={key: getattr(item, key) for key in same})
                return _swap_item(plan, d, p, new), change

    new = transport_item(option, plan.days[target].date).model_copy(
        update={"id": next_id(plan, "it")}
    )
    day_items = plan.days[target].items
    ordered = (new, *day_items) if option.leg == "outbound" else (*day_items, new)
    return _set_items(plan, target, ordered), change


# Replace one day's items, keeping the transport items that stand for chosen options
def _replace_day(plan: Plan, op: ReplaceDay, request: TripRequest) -> tuple[Plan, Change]:
    day = _day_index(plan, request, op.date, op.op)
    old = plan.days[day].items
    known = {i.id for i in old if not i.option_id}
    items = _keep_known_ids([i.model_copy(update={"option_id": None}) for i in op.items], known)
    ordered = items
    for item in (i for i in old if i.option_id):
        if item.start_time is None and leg_of(plan, item) == "outbound":
            ordered = (item, *ordered)
        else:
            ordered = insert_sorted(ordered, item)
    return _set_items(plan, day, ordered), Change("replace_day", day=op.date, count=len(items))


# The leg of the option a transport item stands for
def leg_of(plan: Plan, item: PlanItem) -> Leg | None:
    return next((o.leg for o in plan.transport_options if o.id == item.option_id), None)


# The day of the item whose title or place shares the longest run of words with the message; None
# when nothing matches or the best matches are on different days.
# ponytail: word runs, no synonyms; the visitor is asked for the day when it finds none
def find_day(plan: Plan, message: str) -> date | None:
    said = f" {fold_place(message)} "
    best, days = 0, set[date]()
    for day in plan.days:
        for item in day.items:
            for name in (item.title, item.location or ""):
                words = fold_place(name).split()
                shared = _longest_run(words, said)
                if shared < min(MIN_SHARED_WORDS, len(words)) or not shared:
                    continue
                if shared > best:
                    best, days = shared, set()
                if shared == best:
                    days.add(day.date)
    return days.pop() if len(days) == 1 else None


# The length of the longest run of consecutive words found in the text
def _longest_run(words: list[str], text: str) -> int:
    return next(
        (
            size
            for size in range(len(words), 0, -1)
            for start in range(len(words) - size + 1)
            if f" {' '.join(words[start : start + size])} " in text
        ),
        0,
    )
