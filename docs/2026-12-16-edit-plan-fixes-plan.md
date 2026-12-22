# Edit-plan fixes Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The chat edit of a trip changes only what the visitor asked, places new items at a real time, says every moved slot, and says nothing changed when nothing did.

**Architecture:** All rules live in code around the one existing edit LLM call: `src/domain/plan_edit.py` validates and applies the model's operations, `src/orchestration/edit_replies.py` words the reply, `src/orchestration/flows/edit_plan.py` decides whether to save. The prompt gains rules so the model gets it right the first time; code rejects what breaks them and the existing repair round in `call_json` asks again. The frontend stops re-sorting items.

**Tech Stack:** Python 3.12, pydantic v2, pytest, psycopg 3 (integration tests); React + TypeScript, Vitest, Testing Library.

**Spec:** `docs/2026-12-15-edit-plan-fixes-design.md` (issues in `docs/ISSUE.md`)

## Global Constraints

- No new LLM call on a message's path (CLAUDE.md: needs the user's approval).
- No database schema change, no new migration.
- Python commands run with `UV_PROJECT_ENVIRONMENT=../.venv`; never create `./.venv`.
- Lint and type-check only the files you change: `UV_PROJECT_ENVIRONMENT=../.venv uv run ruff check <paths> && UV_PROJECT_ENVIRONMENT=../.venv uv run ruff format <paths> && UV_PROJECT_ENVIRONMENT=../.venv uv run mypy <paths>`.
- No id (`it_N`, `ck_N`, `tr_N`, `ac_N`) ever reaches the visitor.
- Visitor-facing copy comes in (English, Vietnamese) pairs in `src/orchestration/edit_replies.py`.
- Do not commit; the user reviews and commits.

## Review Focus

1. A retimed item moved past its neighbour (massage 15:45 → 19:30 while dinner is at 19:15): the visitor expects the day re-ordered, not a rule error. Pinned in Task 1 (`test_retimed_item_moves_into_time_order`).
2. A retimed item with no end time: the line must still read cleanly ("16:30", not "16:30-None"). Pinned in Task 1 (`test_retime_line_without_end_time`).
3. The model rewrites the checklist with the same entries but without their ids: the visitor expects "nothing changed", not a save. Pinned in Task 3 (`test_checklist_rewritten_without_ids_is_no_change`).
4. The explanation cites an id that is not in the plan (`it_99`): it must vanish, not show. Pinned in Task 4 (`test_unknown_id_is_dropped`).
5. The outbound ticket item with no start time stays first on screen once the frontend stops sorting. Pinned in Task 6 (`keeps_the_items_in_the_order_the_server_sent`).

---

### Task 1: Moving an item to make room, and saying so

**Files:**
- Modify: `src/domain/plan_edit.py` (`UpdateItem` ~87, `ChangeKind` ~187, `Change` ~206, `apply_edit` ~245, `apply_op` `UpdateItem` case ~289)
- Modify: `src/orchestration/edit_replies.py` (`CHANGE_LINES` ~34, `change_line` ~123)
- Test: `tests/unit/test_plan_edit.py`, `tests/unit/test_edit_replies.py`

**Interfaces:**
- Produces: `UpdateItem.reason: Literal["asked", "make_room"] = "asked"`; `ChangeKind` gains `"retime_item"`; `Change` gains `old_slot: str = ""` and `new_slot: str = ""`; a slot is `"HH:MM-HH:MM"`, or `"HH:MM"` when the item has no end time.

- [ ] **Step 1: Write the failing tests** in `tests/unit/test_plan_edit.py` (day 2026-12-20 of the Da Lat fixture: `it_2` 13:30-14:30, `it_3` 16:00-18:00 "Đi bộ quanh hồ Xuân Hương", `it_4` 19:00-21:00)

```python
def make_room(item_id: str, **changes: Any) -> UpdateItem:
    return UpdateItem(op="update_item", item_id=item_id, reason="make_room", changes=ItemChanges(**changes))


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
```

and in `tests/unit/test_edit_replies.py`:

```python
def test_retime_line_names_both_slots():
    change = Change("retime_item", title="Massage", old_slot="15:45-17:15", new_slot="16:30-18:00")
    assert change_line(change, VI) == "Dời giờ Massage: 15:45-17:15 → 16:30-18:00"
    assert change_line(change, EN) == "Moved Massage: 15:45-17:15 → 16:30-18:00"


def test_retime_line_without_end_time():
    change = Change("retime_item", title="Cà phê", old_slot="15:00", new_slot="16:00")
    assert change_line(change, VI) == "Dời giờ Cà phê: 15:00 → 16:00"
```

- [ ] **Step 2: Run them and see them fail**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_edit.py tests/unit/test_edit_replies.py -v`
Expected: the new tests FAIL (`reason` is an unknown field; `retime_item` is not a `ChangeKind`). `test_every_kind_has_a_line_in_both_languages_without_ids` fails too once the kind exists without a line, which Step 3 fixes.

- [ ] **Step 3: Implement**
  - `UpdateItem.reason` as in Interfaces, with the field description `"make_room when the visitor did not mention this item and it only moves out of the way"` (the model sees it through `compact_schema`).
  - In `apply_op`'s `UpdateItem` case, before any other check: if `op.reason == "make_room"` and the changed fields (`op.changes.model_dump(exclude_none=True)`) hold anything other than `start_time` / `end_time`, raise `EditRejected` with the exact message from the test.
  - When the changed fields are non-empty and only times, return `Change("retime_item", title=new.title, old_slot=_slot(old), new_slot=_slot(new))`, whatever the reason. Add `_slot(item: PlanItem) -> str`.
  - When `start_time` changed, remove the item and put it back with `insert_sorted` instead of `_swap_item`.
  - In `apply_edit`, the kept-price block reads the new item by `op.item_id` (via `_find_item(plan, ...)`), not by the old position, since the item may have moved.
  - `CHANGE_LINES["retime_item"] = ("Moved {title}: {old_slot} → {new_slot}", "Dời giờ {title}: {old_slot} → {new_slot}")`; `change_line` passes `old_slot` and `new_slot` to `format`.

- [ ] **Step 4: Run the tests and see them pass**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_edit.py tests/unit/test_edit_replies.py tests/unit/test_plan_editor.py -v`
Expected: all PASS.

---

### Task 2: A new item must have a start time

**Files:**
- Modify: `src/domain/plan_edit.py` (`apply_op` `AddItem` case ~283)
- Test: `tests/unit/test_plan_edit.py`

**Interfaces:**
- Consumes: nothing from Task 1.
- Produces: `add_item` with `item.start_time is None` raises `EditRejected(["add_item: give the new item a start_time"])`. Untimed items stay valid everywhere else (`replace_day`, linked ticket items).

- [ ] **Step 1: Write the failing test**

```python
def test_add_item_without_a_start_time_is_rejected():
    new = PlanItem(title="Cà phê", category="food")
    with pytest.raises(EditRejected) as raised:
        run(PLAN, ops_of(AddItem(op="add_item", date=date(2026, 12, 20), item=new)), REQ)
    assert raised.value.errors == ["add_item: give the new item a start_time"]
```

- [ ] **Step 2: Run it and see it fail**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_edit.py::test_add_item_without_a_start_time_is_rejected -v`
Expected: FAIL, no `EditRejected` raised.

- [ ] **Step 3: Implement** the check at the top of the `AddItem` case, before the item is given an id.

- [ ] **Step 4: Fix the tests whose test data had no start time.** Give the item `start_time="10:00"` in `test_new_items_get_fresh_ids_that_do_not_collide` and `test_add_item_outside_the_trip_is_rejected` (that test is about the date, so it must still fail on the date). Check `tests/unit/test_plan_editor.py` around line 45 the same way.

- [ ] **Step 5: Run the tests and see them pass**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit -v`
Expected: all PASS.

---

### Task 3: An operation that changes nothing reports nothing

**Files:**
- Modify: `src/domain/plan_edit.py` (`apply_edit` ~245)
- Test: `tests/unit/test_plan_edit.py`

**Interfaces:**
- Consumes: `apply_op` as left by Tasks 1-2.
- Produces: `EditResult.changed` holds only operations that made the plan different. When every operation was a no-op, `changed == []` and `plan` equals the input apart from `assign_ids`.

- [ ] **Step 1: Write the failing tests**

```python
def test_checklist_rewritten_as_it_was_is_no_change():
    result = run(PLAN, edit(UpdateChecklist(op="update_checklist", items=PLAN.checklist)), REQ)
    assert result.changed == [] and result.plan.checklist == PLAN.checklist


def test_checklist_rewritten_without_ids_is_no_change():
    entries = tuple(c.model_copy(update={"id": ""}) for c in PLAN.checklist)
    result = run(PLAN, edit(UpdateChecklist(op="update_checklist", items=entries)), REQ)
    assert result.changed == []


def test_update_to_the_same_values_is_no_change():
    old = item_of(PLAN, "it_3")
    op = UpdateItem(op="update_item", item_id="it_3", changes=ItemChanges(start_time=old.start_time))
    assert run(PLAN, edit(op), REQ).changed == []
```

- [ ] **Step 2: Run them and see them fail**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_edit.py -k no_change -v`
Expected: FAIL, `changed` holds one `Change`.

- [ ] **Step 3: Implement.** In `apply_edit`'s `else` branch, when the operation did not change the plan, keep the plan as it was before the operation and append no change; otherwise append it as now. Checklists are compared by content, ignoring ids: the tuple `(label, category, price_per_person, price_currency, done)` per entry, in order. Everything else is compared with `==` on the plan.

- [ ] **Step 4: Run the tests and see them pass**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit -v`
Expected: all PASS.

---

### Task 4: No save when nothing changed, and no ids in the reply

**Files:**
- Modify: `src/orchestration/edit_replies.py` (new `without_ids`)
- Modify: `src/orchestration/flows/edit_plan.py` (~229-261)
- Modify: `docs/chat-intents.md` (the `edit_plan` bullets ~80-86 and every `edit_plan.py:N` reference)
- Check: `docs/intent-flow.html` (`STEPS` of edit_plan)
- Test: `tests/unit/test_edit_replies.py`, `tests/integration/test_chat_service.py`

**Interfaces:**
- Consumes: `EditResult.changed` may be empty (Task 3).
- Produces: `without_ids(text: str, plan: Plan) -> str` in `edit_replies.py`.

- [ ] **Step 1: Write the failing unit tests** in `tests/unit/test_edit_replies.py`

```python
def test_known_ids_become_their_names():
    plan = dalat_plan()
    text = without_ids("Kem đã có trong mục ck_3, giữ it_3.", plan)
    assert text == f"Kem đã có trong mục {plan.checklist[2].label}, giữ {plan.days[0].items[2].title}."


def test_unknown_id_is_dropped():
    assert without_ids("Bỏ it_99 rồi.", dalat_plan()) == "Bỏ rồi."
```

- [ ] **Step 2: Write the failing integration test** in `tests/integration/test_chat_service.py`

```python
def test_checklist_that_did_not_change_saves_nothing(db_pool, db_conn, conversation, ready_trip):
    same = json.dumps({
        "ops": [{"op": "update_checklist", "items": dalat_plan().model_dump(mode="json")["checklist"]}],
        "explanation": "Áo ấm đã có trong mục ck_3.",
    })
    rig = Rig(db_pool, [edit_route(call("edit_checklist")), same])
    events = rig.say(conversation.id, "thêm áo ấm vào danh sách chuẩn bị", ready_trip, 1)
    text = spoken(events)
    assert "plan" not in kinds(events) and get_trip(db_conn, ready_trip.id).plan_revision == 1
    assert "đã đúng như vậy" in text and "Đã đổi" not in text and "ck_3" not in text
    assert text.startswith("Áo ấm đã có trong mục ")
```

- [ ] **Step 3: Run them and see them fail**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_edit_replies.py tests/integration/test_chat_service.py::test_checklist_that_did_not_change_saves_nothing -v`
Expected: FAIL (`without_ids` missing; the integration test sees a `plan` event).

- [ ] **Step 4: Implement**
  - `without_ids`: replace each match of `r"\b(it|ac|tr|ck)_\d+\b"` with the name of the thing it names in `plan` (item title, checklist label, transport option summary, stay name), drop unknown ones, then collapse repeated spaces and a space before punctuation.
  - In `edit_plan.run`: pass the explanation through `without_ids(…, edit.plan)` where it is set. Add `"set_trip_days"` to `queries` only when `result.changed` is non-empty.
  - The `NOTHING_CHANGED` reply becomes the cleaned explanation, if any, then `NOTHING_CHANGED`, joined by a blank line.

- [ ] **Step 5: Run the tests and see them pass**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit tests/integration/test_chat_service.py -v`
Expected: all PASS (needs `docker compose up -d db`).

- [ ] **Step 6: Update the docs.** Add to the `edit_plan` bullets of `docs/chat-intents.md`: a no-op edit is not saved and gets the explanation plus "Chuyến đi đã đúng như vậy rồi"; the explanation is stripped of ids by `without_ids`; `update_item` with `reason: make_room` may change only times, and every times-only change reads "Dời giờ X: cũ → mới"; `add_item` needs a `start_time`. Re-check every `src/orchestration/flows/edit_plan.py:N` reference in that file against the edited file. Edit `docs/intent-flow.html` `STEPS` only if it describes the edit_plan save branch.

---

### Task 5: Prompt rules for the editor

**Files:**
- Modify: `src/core/prompts.py` (`plan_editor_prompt` `<rules>`, ~303-318)
- Test: `tests/unit/test_plan_editor.py`

**Interfaces:**
- Consumes: `reason` and `make_room` names from Task 1.

- [ ] **Step 1: Write the failing test**

```python
def test_prompt_states_the_edit_rules():
    from core.prompts import plan_editor_prompt

    for rule in ('reason "make_room"', "start_time and an end_time", "Never write an id"):
        assert rule in plan_editor_prompt
```

- [ ] **Step 2: Run it and see it fail**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_editor.py::test_prompt_states_the_edit_rules -v`
Expected: FAIL.

- [ ] **Step 3: Add these three lines to `<rules>`**, after the "Items on a day stay in start_time order" line:

```
- Leave every item the visitor did not mention as it is. If a new or changed item overlaps another, you may move that other item with update_item and reason "make_room", changing only its start_time and end_time.
- Every item you add has a start_time and an end_time inside the part of the day the visitor named (morning, afternoon, evening).
- Never write an id (it_3, ck_2) in the explanation; name the place or entry instead.
```

- [ ] **Step 4: Run the tests and see them pass**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_editor.py -v`
Expected: all PASS.

---

### Task 6: The itinerary shows items in the server's order

**Files:**
- Modify: `frontend/src/components/PlanView.tsx:197-198`
- Test: `frontend/src/components/PlanView.test.tsx:27-36`

**Interfaces:**
- Consumes: the backend keeps each day's items in order (`insert_sorted`, `_replace_day`, `check_plan`).

- [ ] **Step 1: Replace the test `renders_one_card_per_day_with_items_in_time_order`** (it reverses the items and expects them re-sorted, which is the behaviour being removed) with:

```tsx
it("keeps_the_items_in_the_order_the_server_sent", () => {
  const trip = seeded(DOMESTIC_TRIP_ID);
  const [first, ...rest] = trip.plan.days;
  const untimed = { ...first.items[1], id: "it_99", title: "Afternoon coffee", start_time: null, end_time: null };
  const days = [{ ...first, items: [...first.items, untimed] }, ...rest];
  renderPlan({ ...trip, plan: { ...trip.plan, days } });
  const cards = within(screen.getByRole("tabpanel", { name: "Itinerary" })).getAllByRole("heading", { level: 3 });
  expect(cards).toHaveLength(4);
  const titles = within(cards[0]?.closest("li") as HTMLElement).getAllByRole("listitem").map((li) => li.textContent);
  expect(titles.at(-1)).toContain("Afternoon coffee");
  expect(titles[0]).toContain(first.items[0].title);
});
```

If the type checker reads `first` as possibly undefined, narrow it with an `as` cast, the way `seeded` already does in this file.

- [ ] **Step 2: Run it and see it fail**

Run: `cd frontend && npx vitest run src/components/PlanView.test.tsx`
Expected: FAIL, "Afternoon coffee" is sorted first.

- [ ] **Step 3: Implement.** Drop the `.toSorted(...)` call and map `day.items` as they are.

- [ ] **Step 4: Run the checks**

Run: `cd frontend && npm test && npm run lint && npm run build`
Expected: all pass.

---

### Task 7: Find the cause of ISSUE-1, close the issues

**Needs from the user:** read access to the production database, or the `fly logs` output around the message "đổi plan ngày 2 nhẹ nhàng hơn" sent on 2026-12-15.

**Files:**
- Modify: `docs/ISSUE.md`

- [ ] **Step 1: Read the calls of that message**

```sql
SELECT c.purpose, c.model_id, c.outcome, c.error, c.latency_ms, c.created_at
FROM llm_calls c JOIN messages m ON m.id = c.message_id
WHERE m.content = 'đổi plan ngày 2 nhẹ nhàng hơn'
ORDER BY c.created_at;
```

Or in the logs, the lines `itinerary edit failed:` and `edited plan breaks rules:` at that time.

- [ ] **Step 2: Write the cause under ISSUE-1 in `docs/ISSUE.md`.** If it is overlapping times or order, note that Tasks 1 and 5 address it. If it is something else, stop and bring it to the user as a new change; do not fix it inside this plan.

- [ ] **Step 3: Mark ISSUE-2, ISSUE-3 and ISSUE-4 fixed in `docs/ISSUE.md`**, each with the task that fixed it, and note that use case 05 is to be re-run on a new trip once the daily AI limit has reset.
