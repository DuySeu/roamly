# Trip chat: reply language and the missing feedback buttons

Short design, 2026-12-10.

## Why

In the trip page chat, after a plan edit, a visitor who writes in Vietnamese gets an English answer. They also see no copy/like/dislike buttons under the reply until they reload the page.

## What happens today

- `plan_editor_prompt` asks for the explanation in `{language}`, the trip's language (`src/planning/plan_editor.py:109`), not in the language of the message. A trip saved as `en` always explains in English.
- The "Changed" lines under the explanation are written by code in English only and show internal ids, for example `Set accommodation ac_4 …` (`src/domain/plan_edit.py`). Only the "Đã đổi:" header and the fixed replies are localized (`localized(message, ...)`).
- The action bar (`MessageActions`) shows under a saved reply. After a plan edit in the trip chat it is missing until a reload, and the cause is not yet known.

## Goals

- The reply to a plan edit follows the language of the visitor's message, for both the model's explanation and the code-written change lines.
- The plan's own text (item titles, notes) stays in the trip's language, so one plan never mixes two languages.
- The change lines show no internal ids (`it_3`, `ac_4`, `tr_1`, `ck_2`).
- The action bar shows under a plan-edit reply as soon as the reply is saved, without a reload.

## Non-goals

- Changing `trips.language` from chat (a language change is still an explicit `update_request`).
- Better detection of Vietnamese typed without diacritics.
- Localizing the `over_budget` plan warning text.
- Storing feedback (`submitFeedback` stays a stub).

## Approaches (A picked)

- **A, picked:** the prompt asks for the explanation "in the language of `<request>`", like the other chat prompts. Item text stays `{language}`. The change lines get a Vietnamese version, picked with the same diacritics check as `localized`. No extra LLM call. Known limit: Vietnamese typed without diacritics gets a Vietnamese explanation but English change lines.
- B: as A, but the model also returns a `reply_language` field in the same call, and code uses it for the change lines. Handles unaccented Vietnamese, at the cost of a schema change and its validation.
- C: switch the trip's language when the visitor chats in Vietnamese. Rejected: it mixes languages in the plan and turns a reply fix into a data change.

## Design

1. **Prompt:** in `plan_editor_prompt`, split the language rule. Item text is written in `{language}`; the explanation is written in the language of `<request>`, whatever the language of the plan.
2. **Change lines:** `apply_edit` describes each operation in a language-neutral form (kind, title, date, …) instead of an English sentence. `edit_plan.run` renders the lines through `(English, Vietnamese)` templates with `localized(message, ...)`, using titles without ids. This covers every operation, including the `update_request` line ("Updated request: travelers" names its fields in the visitor's language).
3. **Feedback buttons:** first write a frontend test that reproduces the case: the trip chat, a reply with a `plan` event (and one for the re-plan reply), then the conversation refetch. Assert the "Message actions" toolbar appears without a remount. Find the root cause from the failing test and fix it there. If the fix needs anything beyond the chat stream and thread rendering (for example a backend change), stop and raise it before building.
4. **Tests:** a unit test for the prompt rule (the explanation is tied to `<request>`), unit tests for the localized change lines in both languages with no ids, and the frontend test above.
5. **Docs:** `docs/chat-intents.md` (the `edit_plan` reply: explanation in the message's language, localized change lines; check the cited `edit_plan.py` line numbers) and the `edit_plan` steps in `docs/intent-flow.html`, if the steps name the reply language. No schema or API change.

## Added after review: two UI changes

The visitor asked for these together with the fixes above.

6. **Bigger logo at the top of the sidebar.** Today the logo (`Sidebar.tsx`) is the 20px `BrandMark` and the app name in 16px bold. Make it the section-title size: the name at 20/28 700 `tracking-tight` (`text-xl`) and the mark at 24px. `BrandMark` takes an optional `size` (default 20) so the other places that use it (`AppShell` top bars) keep their size. (Sizes are my call.)
7. **The app's logo on the chat welcome panel.** Both welcome panels in `ChatPanel.tsx` (ChatPage discovery and the trip panel) show a 28px `sparkles` icon in the 56px `--accent` circle. Replace it with `BrandMark` at 28px in the same circle. The "Thinking..." line keeps `sparkles`. (Keeping the circle and halo is my call.)
8. **Design guide:** `frontend/CLAUDE.md` updates the sidebar logo line and the chat welcome panel row to match, since the guide is changed in place for any direction change.

## Left to the builder

- Exact Vietnamese wording of each change line.
- The shape of the language-neutral change description returned by `apply_edit`.
