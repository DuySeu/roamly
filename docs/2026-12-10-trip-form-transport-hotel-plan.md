# Trip form transport & hotel choice — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The trip form lets the visitor give their own transport (outbound, return, getting around) and hotel, or leave each to the AI. A generated plan holds exactly one option per leg and one hotel, and its itinerary favours sights near that hotel, each with a hint on how to get there.

**Architecture:** `TripRequest` gains two optional structured choices (`transport`, `stay`), stored as two JSONB columns. A new pure module `domain/fixed_choices.py` turns choices into plan parts, and turns a plan back into choices. The planner's `_assemble` overwrites whatever the model wrote for the fixed parts, so neither the model nor the budget cut can change them. A chat edit that changes a fixed part writes the recomputed choice back with the plan in one `save_plan` call. No new LLM call is added anywhere.

**Tech Stack:** Python 3.12, Pydantic v2, psycopg 3, Postgres 17, FastAPI; React + TypeScript + Vitest.

**Spec:** `docs/2026-12-10-trip-form-transport-hotel-design.md` (in Vietnamese; it holds the reasons, this plan holds the names).

## Global Constraints

- Run Python tools with `UV_PROJECT_ENVIRONMENT=../.venv uv run …`. Never create `./.venv`.
- No new LLM call on any path. `generate_plan` stays 1 call + 1 optional budget-cut call.
- Prices typed by the visitor are **VND**. Times are `"HH:MM"` only; the date comes from `start_date` (outbound) or `end_date` (return).
- `StayChoice.text` is 1–200 characters, NFC (reuse `PlaceText`).
- Same-day trip (`start_date == end_date`): no hotel. `stay` is rejected and 0 accommodation is valid.
- "Exactly 1 per leg / exactly 1 hotel" is checked only when a plan is generated, never on a chat edit.
- `rooms = ceil(travelers / 2)` for a visitor's hotel.
- New `PriceBasis` value `"visitor"`. New `TransportMode` value `"walk"` (not allowed for outbound/return legs).
- `PlanItem.getting_there: str | None`, max 120 characters. It is informational and never added to costs.
- Applied migrations are never edited. The new one is `sql/migrations/0004_trip_transport_stay.sql`.
- Lint only the files you change (`ruff check`, `ruff format`, `mypy` on those paths).
- Docs move with behavior: `docs/api.md`, `docs/database-schema.drawio`, `docs/chat-intents.md`, `docs/intent-flow.html` (see the tasks that own them).

## Review Focus

1. **Fixed leg with no `depart_time`.** The transport item has no time and goes first on day 1 or last on the final day. Pinned in Task 3.
2. **Re-plan after a chat date change.** The visitor's times stay and land on the new dates. Pinned in Task 3: build options from a request with moved dates.
3. **Chat edit on an AI-chosen trip** (`transport`/`stay` null). Nothing is written back and the request columns are unchanged. Pinned in Task 3 and Task 6.
4. **Visitor price on a trip abroad.** The VND price is accepted by the currency rule and counted in `total_cost_vnd` and the budget check. Pinned in Task 5.
5. **Hotel text of 201 characters, or only spaces.** The API returns 422 and the form shows its error. Pinned in Task 1 (domain) and Task 8 (form).

---

### Task 1: Request choices and new plan values (domain)

**Files:**
- Modify: `src/domain/trip_request.py`
- Modify: `src/domain/plan.py`
- Test: `tests/unit/test_trip_request.py`, `tests/unit/test_plan.py`

**Interfaces:**
- Produces (in `domain/trip_request.py`):
  - `LegMode = Literal["flight", "train", "bus", "car", "motorbike", "boat"]`
  - `TransportMode = Literal[LegMode, "walk"]`
  - `LocalMode = Literal["walk", "motorbike", "car", "bus"]`
  - `class LegChoice(BaseModel, frozen)`: `mode: LegMode`, `depart_time: str | None` (pattern `^([01]\d|2[0-3]):[0-5]\d$`), `price_per_person: Decimal | None` (`gt=0, max_digits=14, decimal_places=2`).
  - `class TransportChoice(BaseModel, frozen, populate_by_name=True)`: `outbound: LegChoice`, `return_: LegChoice = Field(alias="return")`, `local_mode: LocalMode`. Serialize by alias: `model_dump(by_alias=True)`, JSON key `"return"`.
  - `class StayChoice(BaseModel, frozen)`: `text: PlaceText`, `price_per_night: Decimal | None` (same bounds).
  - `TripRequest.transport: TransportChoice | None = None`, `TripRequest.stay: StayChoice | None = None`.
  - `validate_request` adds the error `"a same-day trip has no hotel"` when `stay` is set and `start_date == end_date`.
- Produces (in `domain/plan.py`): `PriceBasis = Literal["source", "estimate", "visitor"]`, and `PlanItem.getting_there: str | None = Field(default=None, max_length=120)`.

`TimeOfDay` lives in `plan.py`, which imports from `trip_request.py`. Do not import it back. Define the time pattern locally in `trip_request.py`.

- [ ] **Step 1: Write the failing tests**

```python
def test_transport_choice_reads_and_writes_return_key():
    body = {**BASE, "transport": {
        "outbound": {"mode": "flight", "depart_time": "08:00", "price_per_person": "1500000"},
        "return": {"mode": "train", "depart_time": None, "price_per_person": None},
        "local_mode": "motorbike"}}
    req = TripRequest.model_validate(body)
    assert req.transport.return_.mode == "train"
    assert req.model_dump(mode="json", by_alias=True)["transport"]["return"]["mode"] == "train"

def test_walk_is_not_a_leg_mode():
    with pytest.raises(ValidationError):
        LegChoice(mode="walk")

def test_stay_text_is_cleaned_and_bounded():
    assert StayChoice(text="  Mường Thanh, 60 Trần Phú ").text == "Mường Thanh, 60 Trần Phú"
    with pytest.raises(ValidationError):
        StayChoice(text="x" * 201)
    with pytest.raises(ValidationError):
        StayChoice(text="   ")

def test_same_day_trip_rejects_a_stay():
    req = TripRequest.model_validate({**BASE, "end_date": BASE["start_date"], "stay": {"text": "Hotel A"}})
    assert "a same-day trip has no hotel" in validate_request(req, TODAY)

def test_old_plan_json_without_getting_there_loads():   # in test_plan.py
    item = PlanItem.model_validate({"title": "Chợ Đà Lạt", "category": "sightseeing"})
    assert item.getting_there is None
```

Use the module's existing base request dict and today constant. If none exists, add `BASE` and `TODAY` at the top of the test file.

- [ ] **Step 2: Run them and see them fail**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_trip_request.py tests/unit/test_plan.py -v`
Expected: FAIL (ImportError for `LegChoice` / `StayChoice`, unknown field `getting_there`).

- [ ] **Step 3: Implement the models and the rule above.**

- [ ] **Step 4: Run the whole unit suite**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit -q`
Expected: all PASS. Wherever code dumps a `TripRequest` to JSON (jobs, API), the dump must use `by_alias=True`. Grep `model_dump(mode="json")` on requests and add it.

---

### Task 2: Storage and API

**Files:**
- Create: `sql/migrations/0004_trip_transport_stay.sql`
- Modify: `sql/queries/trips.sql` (`create_trip`, `save_plan_with_request`)
- Modify: `src/db/repositories/trips.py` (`TripRow`, `_request_params`)
- Modify: `src/api/schemas/trips.py` (`TripOut`, `trip_request`, the `TripOut` builder)
- Modify: `src/orchestration/state_manager.py` (`trip_request_of`)
- Modify: `src/service/worker/generate_plan.py` (`_request_dict`)
- Modify: `docs/api.md`, `docs/database-schema.drawio`
- Test: `tests/integration/test_schema.py`, `tests/integration/test_api_trips.py`, `tests/integration/test_repositories.py`

**Interfaces:**
- Consumes: `TransportChoice`, `StayChoice` from Task 1.
- Produces:
  - `trips.transport jsonb NULL CHECK (transport IS NULL OR jsonb_typeof(transport) = 'object')`, and the same for `trips.stay`.
  - `TripRow.transport: dict | None`, `TripRow.stay: dict | None`.
  - `_request_params` emits `transport` and `stay` as `Jsonb(...)` or `None`.
  - `TripOut.transport` / `TripOut.stay` in the JSON shape of Task 1 (key `"return"`).
  - All three row→request mappers (`trip_request`, `trip_request_of`, `_request_dict`) carry `transport` and `stay`.

- [ ] **Step 1: Write the failing tests**
  - `test_schema.py::test_trip_transport_and_stay_must_be_objects`: inserting `transport = '[]'::jsonb` raises `CheckViolation`.
  - `test_api_trips.py::test_create_trip_with_choices_round_trips`: POST a body with `transport` (key `"return"`) and `stay`. Then `GET /trips/{id}` returns the same `transport.return.mode`, `stay.text` and `stay.price_per_night`.
  - `test_api_trips.py::test_create_same_day_trip_with_stay_is_422`.
  - `test_api_trips.py::test_stay_text_too_long_is_422` (201 characters).
  - `test_repositories.py::test_save_plan_with_request_overwrites_choices`: `save_plan(..., request=…)` with `stay=None` clears the column.
- [ ] **Step 2: Run them and see them fail**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/integration/test_schema.py tests/integration/test_api_trips.py tests/integration/test_repositories.py -v`
Expected: FAIL (`column "transport" does not exist`).
- [ ] **Step 3: Write the migration, queries, row fields, mappers and `TripOut` fields.**
- [ ] **Step 4: Apply the migration and run the tests**

Run: `PYTHONPATH=src UV_PROJECT_ENVIRONMENT=../.venv uv run python scripts/migrate.py`, then the pytest command from Step 2.
Expected: PASS.
- [ ] **Step 5: Update the docs.** In `docs/api.md`, add `transport`/`stay` to the `POST /trips` body and to the trip response, with one example. In `docs/database-schema.drawio`, add the two columns to `trips`.

---

### Task 3: Choices ↔ plan parts (pure domain)

**Files:**
- Create: `src/domain/fixed_choices.py`
- Modify: `src/utils/xlsx_exporter.py` (import `MODE_LABELS` instead of its own `MODE_TEXT`)
- Test: `tests/unit/test_fixed_choices.py`

**Interfaces:**
- Consumes: Task 1 types; `TransportOption`, `Accommodation`, `Plan` from `domain/plan.py`.
- Produces:
  - `MODE_LABELS: Mapping[Language, Mapping[TransportMode, str]]`. This is the exporter's `MODE_TEXT` moved here, plus `"walk"`: `"Walk"` / `"Đi bộ"`.
  - `fixed_transport_options(request: TripRequest, estimates: Mapping[Leg, TransportOption]) -> tuple[TransportOption, ...]`. Returns `()` when `request.transport` is None. Otherwise it returns three options (`outbound`, `return`, `local`), all `chosen=True`, with `id=""`:
    - `depart = f"{date}T{depart_time}"`, or None without a time.
    - The price is the visitor's (`price_basis="visitor"`, `price_currency="VND"`). Without one, take `estimates[leg]`'s price, currency and `"estimate"` basis; with no estimate either, use 0 VND `"estimate"`.
    - `summary`: outbound/return is `f"{MODE_LABELS[lang][mode]} {origin} → {destination.name}"` (reversed for return). Local is `f"{MODE_LABELS[lang][mode]} – {destination.name}"`.
  - `fixed_stay(request: TripRequest, estimate: Accommodation | None) -> Accommodation | None`. Returns None when `request.stay` is None. Otherwise: `name=stay.text`, `area=""`, `check_in=start_date`, `check_out=end_date`, `rooms=ceil(travelers/2)`, `chosen=True`. The price follows the same rule as transport, per night.
  - `choices_from_plan(plan: Plan, request: TripRequest) -> TripRequest`. Recomputes `transport` and `stay` from the plan's chosen options. A field that is None in `request` stays None.
    - `LegChoice` takes `mode`, `depart[11:16]`, and a price only when the basis is `visitor` or `source`.
    - `local_mode` takes the chosen local option's mode if it is a `LocalMode`, else keeps the old value.
    - `StayChoice.text` is `name`, or `f"{name}, {area}"` when `area` is set, cut to 200 characters. `price_per_night` follows the same basis rule.

- [ ] **Step 1: Write the failing tests**

```python
def test_visitor_price_and_time_are_kept():
    out = {o.leg: o for o in fixed_transport_options(REQ_FIXED, {})}
    assert out["outbound"].depart == "2026-12-20T08:00"
    assert out["outbound"].price_per_person == Decimal("1500000")
    assert out["outbound"].price_basis == "visitor" and out["outbound"].chosen

def test_missing_price_takes_the_model_estimate():
    est = TransportOption(leg="return", mode="train", summary="x", price_per_person=Decimal(900000))
    out = {o.leg: o for o in fixed_transport_options(REQ_FIXED_NO_RETURN_PRICE, {"return": est})}
    assert out["return"].price_per_person == Decimal(900000) and out["return"].price_basis == "estimate"

def test_no_time_means_no_depart():                       # Review Focus 1
    assert {o.leg: o for o in fixed_transport_options(REQ_NO_TIME, {})}["outbound"].depart is None

def test_moved_dates_keep_the_time():                     # Review Focus 2
    moved = REQ_FIXED.model_copy(update={"start_date": date(2026, 12, 22), "end_date": date(2026, 12, 25)})
    assert {o.leg: o for o in fixed_transport_options(moved, {})}["outbound"].depart == "2026-12-22T08:00"

def test_stay_rooms_and_dates():
    stay = fixed_stay(REQ_FIXED.model_copy(update={"travelers": 3}), None)
    assert stay.rooms == 2 and stay.check_in == REQ_FIXED.start_date and stay.chosen

def test_choices_from_plan_leaves_ai_trips_alone():       # Review Focus 3
    assert choices_from_plan(dalat_plan(), dalat_request()) == dalat_request()

def test_choices_from_plan_reads_a_changed_hotel():
    plan = plan_with_stay(Accommodation(name="Ana Mandara", area="Phường 5", ...chosen=True))
    assert choices_from_plan(plan, REQ_FIXED).stay.text == "Ana Mandara, Phường 5"
```

Build `REQ_FIXED` (Hà Nội → Đà Lạt, 2026-12-20 to 2026-12-23, flight 08:00 1,500,000; return same; local motorbike; stay "Hotel A" 800,000) on top of `tests/fixtures/builders.dalat_request()`. Add it to `builders.py` as `dalat_fixed_request()`.

- [ ] **Step 2: Run and see it fail**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_fixed_choices.py -v`
Expected: FAIL (module not found).
- [ ] **Step 3: Implement the module, and switch the exporter to `MODE_LABELS`.**
- [ ] **Step 4: Run the tests**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_fixed_choices.py tests/unit/test_xlsx_exporter.py -v`
Expected: PASS.

---

### Task 4: Research queries follow the choices

**Files:**
- Modify: `src/research/queries.py` (`build_queries`)
- Test: `tests/unit/test_queries.py`, `tests/unit/test_research_service.py`

**Interfaces:**
- Consumes: `TripRequest.transport`, `TripRequest.stay`.
- Produces: `build_queries(request) -> dict[ResearchKind, str]` omits `"transport"` when `request.transport` is set, and omits `"accommodation"` when `request.stay` is set. With `stay` set, `"activities"` becomes:
  - VN: `f"địa điểm tham quan gần {stay.text} {place} {styles}"`
  - abroad: `f"top things to do near {stay.text} {place} {styles}"`

  `run_research` needs no change: an omitted kind is never searched, so it never lands in `failed_kinds`.

- [ ] **Step 1: Write the failing tests:**
  - `test_fixed_transport_skips_the_transport_search`: `"transport" not in build_queries(dalat_fixed_request())`.
  - `test_fixed_stay_searches_near_the_hotel`: `"accommodation"` is absent and `"gần Hotel A"` is in the activities query.
  - In `test_research_service.py`, `test_skipped_kinds_are_not_failed`: with the fixed request, `bundle.failed_kinds == ()`.
- [ ] **Step 2: Run and see them fail.** Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_queries.py tests/unit/test_research_service.py -v`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the same command.** Expected: PASS.

---

### Task 5: Rules and planner

**Files:**
- Modify: `src/domain/plan_rules.py`
- Modify: `src/planning/plan_generator.py` (`_prompt_content`, `_assemble`, `generate_plan`)
- Modify: `src/core/prompts.py` (`planner_prompt`, `budget_cut_prompt`)
- Modify: `tests/fixtures/builders.py` and the fake model outputs in `tests/unit/test_plan_generator.py` (1 option per leg, 1 hotel)
- Modify: `docs/intent-flow.html` (the plan-generation steps in `STEPS`, if they mention option counts or the research kinds)
- Test: `tests/unit/test_plan_rules.py`, `tests/unit/test_plan_generator.py`, `tests/integration/test_generate_plan_job.py`

**Interfaces:**
- Consumes: `fixed_transport_options`, `fixed_stay` (Task 3).
- Produces: `check_plan(plan, request, known_source_ids, strict_counts: bool = False) -> RuleResult`.
  - Always: the current rules, minus the "2 to 3 options" count. Keep "1 chosen per outbound/return leg" and "at most 1 chosen stay".
  - Only when `strict_counts`:
    - `"transport: the {leg} leg needs exactly 1 option, found {n}"` for outbound and return.
    - `"transport: the local leg has at most 1 option, found {n}"`.
    - `"accommodation: needs exactly 1 chosen stay, found {n}"`, or, when `start_date == end_date`, `"accommodation: a same-day trip has no stay, found {n}"`.
  - `generate_plan` passes `strict_counts=True` to both its `check` closure and its final `check_plan`. The chat editor and `edit_plan` flow keep the default.

**`_assemble` changes:**
- Before linking transport items, when `request.transport` is set:
  - Build `estimates = {o.leg: o for o in draft.transport_options}`.
  - Replace `transport_options` with `fixed_transport_options(request, estimates)`.
- When `request.stay` is set:
  - Pick `estimate` = the draft's chosen stay, else its first stay.
  - Replace `accommodation` with `(fixed_stay(request, estimate),)`.

Because the budget-cut answer goes through `_assemble` too, the fixed parts survive it.

**`_prompt_content` additions to `<trip>`:**
- `transport: fixed by the visitor, do not write outbound or return options of your own except one per leg carrying your price estimate; outbound {mode} departs {time or "time unknown"}, {price or "price unknown"}; return …; getting around: {local_mode}`, or `transport: choose exactly one option per leg`.
- `stay: fixed by the visitor: {text}, {price or "price unknown"} per night; write one stay with your price estimate`, or `stay: choose one`. For a same-day trip: `stay: none, same-day trip`.

**`planner_prompt` rule lines to replace and add** (exact intent, wording is yours):
- Transport: exactly 1 option for "outbound" and 1 for "return", each `chosen: true`; at most 1 "local".
- Accommodation: exactly 1 stay with `chosen: true` covering the whole trip; none for a same-day trip.
- When you choose the stay: pick an area within easy reach of many sights in the sources.
- Prefer sights near the stay; put far sights together on one day.
- Every item that is not category "transport" and not at the stay: set `transport_mode` (how to get there from the previous place; use the visitor's getting-around mode unless walking is clearly better) and `getting_there` (under 120 characters, e.g. "Xe máy 10 phút từ khách sạn").
- `budget_cut_prompt`: add "Parts marked fixed by the visitor in <trip> cannot change; cut elsewhere."

- [ ] **Step 1: Write the failing tests**
  - `test_plan_rules.py`:
    - `test_strict_counts_reject_two_outbound_options`
    - `test_strict_counts_need_one_stay`
    - `test_same_day_trip_allows_no_stay`
    - `test_default_check_accepts_old_three_option_plans`: the current `dalat_plan()` with 2–3 options gives `[]` without `strict_counts`.
  - `test_plan_generator.py`:
    - `test_fixed_choices_override_the_model`: the fake model answers with an outbound option at 3,000,000 at 10:00. The plan has the visitor's 1,500,000 at 08:00 and one transport item on day 1 linked to it.
    - `test_budget_cut_keeps_fixed_choices`: the first answer is over budget; after the cut, the fixed stay is still "Hotel A" at 800,000.
    - `test_fixed_price_without_visitor_price_uses_model_estimate`.
    - `test_visitor_vnd_price_abroad_is_counted` (Review Focus 4): Bangkok request with a fixed flight at 4,000,000 VND. `total_cost_vnd` includes 4,000,000 × travelers and there is no currency error.
    - `test_prompt_marks_fixed_parts`: `"fixed by the visitor"` is in `_prompt_content(REQ_FIXED, …)`.
- [ ] **Step 2: Run and see them fail.** Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_rules.py tests/unit/test_plan_generator.py -v`
- [ ] **Step 3: Implement rules, assemble, prompt content and prompt text. Update the fixtures and fake outputs to one option per leg and one stay.**
- [ ] **Step 4: Run the unit suite and the job test**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit tests/integration/test_generate_plan_job.py -q`
Expected: PASS.

---

### Task 6: Chat edits replace and write the choice back

**Files:**
- Modify: `src/domain/plan_edit.py` (`AddTransportOption` handling, `_set_accommodation`)
- Modify: `src/orchestration/flows/edit_plan.py` (the save step)
- Modify: `src/core/prompts.py` (`plan_editor_prompt`: adding a transport option or stay replaces the current one)
- Modify: `docs/chat-intents.md` (the edit ops and the write-back; re-check the `file:line` references it quotes for the two edited files)
- Test: `tests/unit/test_plan_edit.py`, `tests/integration/test_chat_service.py`

**Interfaces:**
- Consumes: `choices_from_plan` (Task 3); `trips.save_plan(..., request=...)` (existing, extended in Task 2).
- Produces:
  - `add_transport_option` removes every other option of the same leg, then chooses the new one. The `choose` field stays in the schema for compatibility but is ignored.
  - `set_accommodation` with a new `accommodation` drops the other stays. With `accommodation_id` it chooses the listed stay as today.
  - In `edit_plan.py`, after `checked`, compute `new_request = choices_from_plan(new_plan, request)`. Pass `request=new_request.model_dump(mode="json", by_alias=True)` to `trips.save_plan` only when `new_request != request`. Otherwise call it exactly as today.

- [ ] **Step 1: Write the failing tests**
  - `test_plan_edit.py::test_added_transport_option_replaces_its_leg`: after the add, the outbound leg holds 1 option, chosen, and day 1's linked item is the new one.
  - `test_plan_edit.py::test_new_stay_replaces_the_old_one`: `len(plan.accommodation) == 1`.
  - `test_chat_service.py::test_edit_of_fixed_hotel_updates_trip_stay`: on a trip created with `stay`, a scripted edit `set_accommodation` to "Ana Mandara" leaves `GET /trips/{id}` with `stay.text == "Ana Mandara"`.
  - `test_chat_service.py::test_edit_on_ai_trip_leaves_choices_null` (Review Focus 3): `transport` and `stay` stay null.
- [ ] **Step 2: Run and see them fail.** Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_edit.py tests/integration/test_chat_service.py -v`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the full backend suite**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest -q`
Expected: PASS. Then run `ruff check`, `ruff format` and `mypy` on every Python file changed in Tasks 1–6.

---

### Task 7: Excel export

**Files:**
- Modify: `src/utils/xlsx_exporter.py` (`_note_text`)
- Test: `tests/unit/test_xlsx_exporter.py`

**Interfaces:**
- Consumes: `MODE_LABELS` (Task 3), `PlanItem.getting_there`, `PriceBasis "visitor"`.
- Produces: the note column (G) starts with `getting_there` when it is set, joined to the existing parts with the separator `_note_text` already uses. A `"visitor"` price gets no estimate marker. Column D shows `"Đi bộ"` / `"Walk"` for `walk`.

- [ ] **Step 1: Write the failing tests:** `test_note_shows_getting_there`, `test_visitor_price_has_no_estimate_marker`, `test_walk_mode_text`.
- [ ] **Step 2: Run and see them fail.** Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_xlsx_exporter.py -v`
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run the same command.** Expected: PASS.

---

### Task 8: Frontend form

**Files:**
- Modify: `frontend/src/api/api.types.ts`
- Modify: `frontend/src/components/validateTripForm.ts`
- Modify: `frontend/src/components/TripForm.tsx`
- Modify: `frontend/src/i18n/en.json`, `frontend/src/i18n/vi.json`
- Modify: `frontend/src/mocks/handlers.ts`, `frontend/src/mocks/mockDb.ts` (accept and echo the new fields)
- Test: `frontend/src/components/validateTripForm.test.ts`, `frontend/src/pages/NewTripPage.test.tsx`

**Interfaces:**
- Produces (in `api.types.ts`):
  - `TRANSPORT_MODES` gains `"walk"`.
  - `LEG_MODES = ["flight","train","bus","car","motorbike","boat"] as const`.
  - `LOCAL_MODES = ["walk","motorbike","car","bus"] as const`.
  - `PriceBasis = "source" | "estimate" | "visitor"`.
  - `LegChoice { mode: LegMode; depart_time: string | null; price_per_person: string | null }`.
  - `TransportChoice { outbound: LegChoice; return: LegChoice; local_mode: LocalMode }`.
  - `StayChoice { text: string; price_per_night: string | null }`.
  - `CreateTripBody` and the trip response type gain `transport: TransportChoice | null`, `stay: StayChoice | null`.
- Produces (in `TripFormValues`):
  - `transport_auto: boolean`
  - `outbound: LegValues`, `return_same: boolean`, `return_leg: LegValues`, where `LegValues = { mode: LegMode; depart_time: string; price: string }`
  - `local_mode: LocalMode`
  - `stay_auto: boolean`, `stay_text: string`, `stay_price: string`
  - Defaults in `fromDraft`: both `*_auto: true`, `return_same: true`, mode `"flight"`, `local_mode: "motorbike"`, empty strings.
- `toCreateTripBody`:
  - `transport` is `null` when `transport_auto`.
  - `return` is a copy of `outbound` when `return_same`.
  - Empty time or price becomes `null`.
  - `stay` is `null` when `stay_auto` or when `start_date === end_date`.
- `validateTripForm` new error keys:
  - `stay_text: "form.errors.stayText"` when not auto and the trimmed text is empty or over 200 characters (Review Focus 5).
  - `"form.errors.price"` on `outbound`/`return_leg`/`stay_price` when non-empty and not > 0. Key the errors as `outbound_price`, `return_price`, `stay_price` and extend `TripFormErrors` to allow them.

**UI** (follow the budget fieldset's radio markup and the budget amount's number display), placed after the budget block:

```
Phương tiện
(•) Chưa có phương án, để AI đề xuất   ( ) Đã có phương án
    Chiều đi:   [Máy bay ▾]  [08:00]  [1.500.000] đ/người
    Chiều về:   [x] Giống chiều đi      (unticked → the same three fields)
    Tại chỗ:    [Xe máy ▾]
Khách sạn                                (hidden when start_date === end_date)
(•) Để AI quyết định   ( ) Đã có khách sạn
    [Tên hoặc địa chỉ khách sạn          ]  [800.000] đ/đêm
```

Time inputs are `type="time"`. Add i18n keys in both files for every label, option, mode (`mode.walk` etc. if missing), placeholder and error.

- [ ] **Step 1: Write the failing tests**
  - `validateTripForm.test.ts`:
    - `stay text required when not auto`
    - `stay text over 200 is an error`
    - `return copies outbound when same`
    - `auto sends null transport and stay`
    - `same-day trip sends null stay`
    - `zero price is an error`
  - `NewTripPage.test.tsx`: choosing "Đã có khách sạn" shows the hotel input; choosing "Đã có phương án" shows the leg fields; the hotel section is gone when both dates are equal.
- [ ] **Step 2: Run and see them fail.** Run (in `frontend/`): `npm test -- validateTripForm NewTripPage`
- [ ] **Step 3: Implement types, values, validation, body mapping, UI and i18n.**
- [ ] **Step 4: Run everything frontend**

Run (in `frontend/`): `npm test && npm run typecheck && npm run lint`
Expected: all pass.

---

### Task 9: Frontend plan view

**Files:**
- Modify: `frontend/src/components/PlanView.tsx` (item `getting_there` line; stays list)
- Modify: `frontend/src/components/TransportOptions.tsx` (a single option per leg reads naturally; keep the list for old plans)
- Modify: `frontend/src/components/Price.tsx` (`visitor` basis → badge `badge.visitorPrice`, "Giá bạn nhập" / "Your price")
- Modify: `frontend/src/components/categoryIcon.ts` (`walk` → lucide `Footprints`)
- Modify: `frontend/src/mocks/fixtures.ts`, `frontend/src/i18n/*.json`
- Test: `frontend/src/components/PlanView.test.tsx`, `frontend/src/components/Price.test.tsx`

**Interfaces:**
- Consumes: Task 8 types; `PlanItem.getting_there: string | null` added to the plan item type in `api.types.ts`.
- Produces: an item with `getting_there` shows it under the title in muted help text with its mode icon. A `visitor` price shows the "Your price" badge, not "Estimate".

- [ ] **Step 1: Write the failing tests:**
  - `PlanView.test.tsx`: `shows how to get to an item`
  - `Price.test.tsx`: `visitor price shows its badge`
- [ ] **Step 2: Run and see them fail.** Run (in `frontend/`): `npm test -- PlanView Price`
- [ ] **Step 3: Implement. Update the mock fixtures to one option per leg, one stay, and a few items with `getting_there`.**
- [ ] **Step 4: Run everything frontend**

Run (in `frontend/`): `npm test && npm run typecheck && npm run lint`
Expected: all pass.
