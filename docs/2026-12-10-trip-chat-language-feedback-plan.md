# Trip chat: reply language, feedback buttons, logo — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A plan-edit reply in the trip chat answers in the language of the visitor's message, with change lines that have no internal ids. Its action bar shows without a reload. The logo is bigger at the top of the sidebar and replaces `sparkles` on the chat welcome panels.

**Architecture:** `apply_edit` returns language-neutral `Change` records instead of English sentences. `edit_plan.run` renders them through `(English, Vietnamese)` templates chosen by `localized(message, ...)`. The plan editor prompt ties the explanation to `<request>`. The action-bar bug is reproduced with a frontend test first and fixed at its root. The UI changes reuse `BrandMark` with a new `size` prop.

**Tech Stack:** Python 3.12, pydantic, pytest; React + TypeScript, Vitest, Testing Library, msw, Tailwind v4.

**Spec:** `docs/2026-12-10-trip-chat-language-feedback-design.md`

## Global Constraints

- No new LLM call on a message's path (CLAUDE.md). The prompt change only rewords one rule in the existing call.
- Item text in the plan stays in the trip's language (`{language}`); only the explanation follows `<request>`.
- Change lines never show ids like `it_3`, `ac_4`, `tr_1`, `ck_2`.
- The language of the change lines is picked with `localized(message, (en, vi))` from `src/orchestration/prompt_text.py` (a diacritics check; unaccented Vietnamese gets English lines by design).
- Frontend: every string comes from `en.json` / `vi.json`, colours and sizes are tokens or Tailwind scale (`frontend/CLAUDE.md` §8). Icons are Lucide, except `BrandMark`.
- Lint only changed files. Python: `UV_PROJECT_ENVIRONMENT=../.venv uv run ruff check <paths> && ... ruff format <paths> && ... mypy <paths>`. Frontend: `cd frontend && npm test && npm run lint && npm run build`.
- Docs that describe changed behavior change in the same task: `docs/chat-intents.md`, `docs/intent-flow.html` (`STEPS.edit`), `frontend/CLAUDE.md`.

## Review Focus

- A request change ("đổi số người đi thành 4") goes through the `update_request` path and its line names the fields in Vietnamese (`số người`): test in Task 1.
- `add_transport_option` with `choose: true` renders as a "chose" line, not an "added" line: test in Task 1.
- A Vietnamese message on an English trip: the explanation rule must not also flip the item text to Vietnamese. The prompt test in Task 2 checks that both rules are present.
- The re-plan reply (text plus "Đã bắt đầu lập lại kế hoạch…") also gets its action bar, not only the in-place edit: test in Task 3.
- The welcome logo stays visible in dark mode (`BrandMark` uses `stroke-primary` / `fill-brand` on an `--accent` circle): a manual check in Task 4.

---

### Task 1: Language-neutral change records, rendered in the message's language

**Files:**
- Modify: `src/domain/plan_edit.py` (`EditResult`, `apply_edit`, `_apply_op`, `_set_accommodation`, `_choose_option`, `_replace_day`)
- Modify: `src/orchestration/flows/edit_plan.py` (render lines; `CHANGED` stays)
- Test: `tests/unit/test_plan_edit.py` (update the 5 `result.changed == [...]` assertions)
- Test: create `tests/unit/test_edit_plan_lines.py`
- Test: `tests/integration/test_chat_service.py:342`

**Interfaces:**
- Produces in `domain/plan_edit.py`:

```python
ChangeKind = Literal[
    "add_item", "update_item", "remove_item", "move_item", "set_accommodation",
    "choose_option", "add_option", "replace_day", "update_checklist", "update_request",
]

@dataclass(frozen=True)
class Change:
    kind: ChangeKind
    title: str = ""            # item title, stay name or option summary
    day: date | None = None    # add_item, move_item, replace_day
    leg: Leg | None = None     # choose_option, add_option
    count: int = 0             # replace_day items, update_checklist entries
    fields: tuple[str, ...] = ()  # update_request, sorted field names
```

  `EditResult.changed: list[Change]`. `_apply_op` and its helpers return `tuple[Plan, Change]`.
- Produces in `orchestration/flows/edit_plan.py`: `change_line(change: Change, message: str) -> str`.

- [ ] **Step 1: Update the domain tests to expect `Change` records**

In `tests/unit/test_plan_edit.py` replace the five string assertions:

```python
assert result.changed == [Change("remove_item", title="Nhà thờ Con Gà và Dinh Bảo Đại")]
assert result.changed == [Change("add_item", title="Cà phê Tùng", day=date(2026, 12, 21))]
assert result.changed == [Change("choose_option", title="Vietjet SGN - DLI", leg="outbound")]
assert result.changed == [Change("set_accommodation", title="Pine Hill Homestay")]
assert result.changed == [Change("update_request", fields=("origin", "travelers"))]
```

Add `test_add_option_with_choose_is_a_choose_change` (an `add_transport_option` op with `choose: true` gives one `Change("choose_option", ...)` with the new option's summary and leg).

- [ ] **Step 2: Write the rendering tests**

In `tests/unit/test_edit_plan_lines.py` (VI = any message with a Vietnamese letter, e.g. `"đổi khách sạn"`; EN = `"change the hotel"`):

```python
def test_vietnamese_message_gets_vietnamese_lines():
    assert change_line(Change("set_accommodation", title="Sun World hotel"), VI) == "Chọn chỗ ở Sun World hotel"
    assert change_line(Change("add_item", title="Bún chả", day=date(2026, 12, 12)), VI) == "Thêm Bún chả vào ngày 12/12/2026"
    assert change_line(Change("update_request", fields=("travelers",)), VI) == "Cập nhật chuyến đi: số người"

def test_english_message_gets_english_lines():
    assert change_line(Change("choose_option", title="Vietjet SGN to DLI", leg="outbound"), EN) == "Chose Vietjet SGN to DLI for getting there"
    assert change_line(Change("update_checklist", count=4), EN) == "Updated the checklist (4 entries)"

@pytest.mark.parametrize("kind", get_args(ChangeKind))
def test_every_kind_has_a_line_in_both_languages_without_ids(kind):
    change = Change(kind, title="X", day=date(2026, 12, 12), leg="return", count=2, fields=("origin",))
    for message in (VI, EN):
        line = change_line(change, message)
        assert line and not re.search(r"\b(it|ac|tr|ck)_\d+\b", line)
```

- [ ] **Step 3: Run both test files; expect failures** (`Change` and `change_line` not defined)

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_edit.py tests/unit/test_edit_plan_lines.py -q`

- [ ] **Step 4: Implement `Change` in `plan_edit.py` and `change_line` in `edit_plan.py`**

Every `_apply_op` branch returns a `Change` in place of its f-string. Use the title of the item *after* the change for `update_item` and the old item's title for `remove_item`, as the strings do today. `change_line` looks up an `(en, vi)` template per kind, picks one with `localized`, and formats it. Dates use `%d/%m/%Y` in both languages. The exact copy:

| kind | English | Vietnamese |
|---|---|---|
| add_item | Added {title} on {day} | Thêm {title} vào ngày {day} |
| update_item | Updated {title} | Cập nhật {title} |
| remove_item | Removed {title} | Bỏ {title} |
| move_item | Moved {title} to {day} | Dời {title} sang ngày {day} |
| set_accommodation | Chose the stay {title} | Chọn chỗ ở {title} |
| choose_option | Chose {title} for {leg} | Chọn {title} cho {leg} |
| add_option | Added {title} ({leg}) | Thêm {title} ({leg}) |
| replace_day | Replaced the plan for {day} ({count} items) | Thay kế hoạch ngày {day} ({count} mục) |
| update_checklist | Updated the checklist ({count} entries) | Cập nhật danh sách chuẩn bị ({count} mục) |
| update_request | Updated the trip: {fields} | Cập nhật chuyến đi: {fields} |

Legs: outbound "getting there" / "chiều đi", return "getting back" / "chiều về", local "getting around" / "đi lại tại chỗ". Request fields, joined with ", ": start_date "start date" / "ngày đi", end_date "end date" / "ngày về", travelers "travelers" / "số người", origin "origin" / "nơi xuất phát", language "language" / "ngôn ngữ".

In `run`, build the list with `change_line(c, message)` where it now joins `result.changed`. The re-plan branch also gets the `update_request` line, as `{explanation}\n\n{CHANGED}\n- {line}\n\n{REPLAN_STARTED}`.

- [ ] **Step 5: Update the integration assertion**

`tests/integration/test_chat_service.py:342`: `"Updated it_3 Cafe by the lake"` becomes `"Updated Cafe by the lake"`. Add `test_vietnamese_edit_lists_changes_in_vietnamese`, a copy of `test_edit_overwrites_plan_before_any_token` with the message `"Đổi tên chỗ đi dạo"`, asserting `"Đã đổi:"` and `"Cập nhật Cafe by the lake"` are in the text.

- [ ] **Step 6: Run the tests; expect them to pass**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_edit.py tests/unit/test_edit_plan_lines.py tests/integration/test_chat_service.py -q`

- [ ] **Step 7: Lint and type-check the changed files** (ruff check, ruff format, mypy on the 4 Python files above)

---

### Task 2: Explanation in the language of the request; docs

**Files:**
- Modify: `src/core/prompts.py` (`plan_editor_prompt`, the rule "Write item text and the explanation in {language}…")
- Test: `tests/unit/test_plan_editor.py`
- Modify: `docs/chat-intents.md`, `docs/intent-flow.html` (`STEPS.edit`)

**Interfaces:**
- Consumes: Task 1's rendered lines, for the docs only.

- [ ] **Step 1: Write the failing test**

```python
def test_explanation_follows_the_request_and_items_follow_the_trip():
    provider = FakeProvider([GOOD])
    propose_edit(make_router(provider), REQ, PLAN, [], "đổi khách sạn", CTX)
    _, system = provider.calls[0]
    assert "Write item text in English" in system  # REQ.language is "en"
    assert "Write the explanation in the language of <request>" in system
```

(Use the name `LANGUAGE_NAMES` gives for `REQ.language`, if it is not "English".)

- [ ] **Step 2: Run it; expect FAIL**

Run: `UV_PROJECT_ENVIRONMENT=../.venv uv run pytest tests/unit/test_plan_editor.py -q`

- [ ] **Step 3: Replace the rule with these two lines**

```
- Write item text in {language}, the language of the plan.
- Write the explanation in the language of <request>, whatever the language of the plan. Keep it to one or two sentences for the visitor.
```

- [ ] **Step 4: Run the plan editor tests; expect PASS** (the existing `"Vietnamese" in system` assertion still holds or is updated to the new wording)

- [ ] **Step 5: Update the docs**

`docs/chat-intents.md`: add one line under the `edit_plan` rules: the explanation is in the language of the message, the item text in the trip's language, and the code writes the "Đã đổi" lines in the message's language (diacritics check), with no ids. Then check the `file:line` references it quotes for `edit_plan.py` after Task 1, e.g. `edit_plan.py:56-58`. `docs/intent-flow.html`: step `"12"` of `STEPS.edit` becomes `"Response: plan mới + danh sách thay đổi theo ngôn ngữ tin nhắn"`.

---

### Task 3: Action bar under a trip-chat edit reply without a reload

**Files:**
- Test: `frontend/src/components/ChatPanel.test.tsx` (next to `edit_reply_invalidates_trip_and_shows_plan_updated`)
- Modify: decided by the root cause. Likely `frontend/src/chat/useChatStream.ts`, `frontend/src/components/ChatPanel.tsx`, `frontend/src/pages/TripPage.tsx` or `frontend/src/mocks/handlers.ts`.

**Interfaces:** none new.

- [ ] **Step 1: Write the reproducing tests**

```ts
it("edit_reply_in_the_trip_chat_gets_the_action_bar_without_a_reload", async () => {
  const { user } = renderApp(`/trips/${DOMESTIC_TRIP_ID}?tab=transport`);
  await screen.findByRole("heading", { level: 1, name: /Đà Lạt in 4 days/ });
  await openTripChat(user);
  await user.type(composer(), "Switch to the flight{Enter}");
  await waitFor(() => expect(screen.getByText("Plan updated")).toBeInTheDocument());
  expect(await screen.findAllByRole("toolbar", { name: "Message actions" })).toHaveLength(1);
});
```

Add a second test, `replan_reply_in_the_trip_chat_gets_the_action_bar_without_a_reload`, that sends a request change ("Change to 4 travelers"; add a mock script reply that answers with the re-plan text and flips the trip to `queued` if `chatScript.ts` has none). Add a third test, `edit_reply_in_a_chat_opened_from_history_gets_the_action_bar`, that opens the seeded conversation from the "Chat history" menu before sending. That is the path in the visitor's screenshot.

- [ ] **Step 2: Run them**

Run: `cd frontend && npx vitest run src/components/ChatPanel.test.tsx -t "action bar"`
Expected: at least one FAIL. If all pass, the mock does not match the real backend. Run the app against the real API (`run` skill), repeat the screenshot's steps, and compare the `POST /chat` stream and the `GET /conversations/{id}` refetch with what `mocks/handlers.ts` does. Change the mock to match, so the test fails, before changing app code. Candidates to check, in order:
  - the refetch after the stream returns the reply without its content, or before it is saved;
  - the trip refetch (`plan` event, or status `queued` after a re-plan) remounts `ChatPanel` and aborts the stream, so `send` returns before it sets `idle`;
  - `liveReply` and `savedCount` when the conversation came from the history menu.

- [ ] **Step 3: Fix the root cause.** Stop and report to the user if the fix needs a backend change.

- [ ] **Step 4: Run the whole frontend suite; expect PASS**

Run: `cd frontend && npm test && npm run lint && npm run build`

---

### Task 4: Bigger sidebar logo; logo on the chat welcome panels

**Files:**
- Modify: `frontend/src/layout/BrandMark.tsx`, `frontend/src/layout/Sidebar.tsx:68-71`, `frontend/src/components/ChatPanel.tsx:397-417`
- Modify: `frontend/CLAUDE.md` (sidebar "Logo" bullet in §5, "Chat welcome panel" row in §7, the `BrandMark` exception in §7's icon rule)
- Test: `frontend/src/layout/AppShell.test.tsx`, `frontend/src/components/ChatPanel.test.tsx`

**Interfaces:**
- Produces: `BrandMark({ size = 20 }: { size?: number })`, setting the svg's `width` and `height`.

- [ ] **Step 1: Write the failing tests**

```ts
// AppShell.test.tsx
it("sidebar_logo_is_section_title_size", async () => {
  renderApp("/");
  const logo = await screen.findByRole("link", { name: "Roamly" }); // within the sidebar nav
  expect(logo).toHaveClass("text-xl");
  expect(logo.querySelector("svg")).toHaveAttribute("width", "24");
});
// ChatPanel.test.tsx
it("welcome_panel_shows_the_app_logo", async () => {
  renderApp("/chat");
  const welcome = (await screen.findByRole("heading", { name: "Where would you like to go?" })).closest("section") as HTMLElement;
  expect(welcome.querySelector("svg")).toHaveAttribute("width", "28");
  expect(welcome.querySelector(".lucide-sparkles")).toBeNull();
});
```

- [ ] **Step 2: Run them; expect FAIL**

Run: `cd frontend && npx vitest run src/layout/AppShell.test.tsx src/components/ChatPanel.test.tsx -t "logo"`

- [ ] **Step 3: Implement**

- `BrandMark` takes `size`.
- The sidebar link becomes `inline-flex items-center gap-2 text-xl font-bold tracking-tight no-underline`, with `<BrandMark size={24} />`.
- Both welcome circles render `<BrandMark size={28} />` in place of `<Sparkles …/>`, keeping the 56px `--accent` circle and its halo. Drop the `Sparkles` import only if nothing else in the file uses it; the "Thinking..." line is in `ChatProgress`.
- `frontend/CLAUDE.md`: in the Logo bullet, write "`BrandMark` (24px) and the app name at 20/28 700". In the welcome panel row, replace "a 28px `sparkles` icon" with "the 28px `BrandMark`".

- [ ] **Step 4: Run the frontend checks; expect PASS**

Run: `cd frontend && npm test && npm run lint && npm run build`

- [ ] **Step 5: Look at it**

Look at ChatPage and the trip chat panel in light and dark, in EN and VI, at 375px and 1280px wide. The logo must be visible on the `--accent` circle in dark mode, and the sidebar name must not wrap or push the mobile close button off the row.
