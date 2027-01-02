# UI design guide - Roamly

**This file is the design guide for this project. Read it fully before writing or changing any UI.**

- Tokens live in `frontend/index.css`, the app's only stylesheet: the tokens, then `@theme inline` mapping them to Tailwind utilities. Never retype the values, never add a hex to a component.
- Everything below is decided. This document is not a starting point to improve on; the direction was chosen from four alternatives.
- If something you need is not covered here, pick the smallest choice consistent with section 1, build it, and say in the chat what you decided so it can be added.
- Direction changes edit this file in place. There is never a second version of it.
- `frontend/ui-component-principles.md` holds the reusable minimum requirements for the components it covers (now the conversation sidebar and the chat input). A change to the behaviour, structure, states or API of one of those components updates that file in the same change, so the two never disagree. A component added to it follows the same rule from then on.

Direction picked 2026-11-16 · Stack: React + TypeScript on Vite, styled with Tailwind CSS v4 (`frontend/`). The only stylesheet is `frontend/index.css`; components style themselves with Tailwind utility classes, and the shared recipes of section 7 live as class strings in `frontend/src/styles/recipes.ts`.

## 1 Direction

**Lagoon** - a calm sea-teal travel assistant: white cards lifted off a cool page, the plan reads like a travel app, not a spreadsheet.

- **Axis:** calm consumer travel app, elevated cards on a cool tinted page.
- **Commits to:** one accent (teal `--primary`) used for actions, links and the selected state only; plan content (times, prices, weather) is readable at a glance in both EN and VI; every price shows its basis (source link, "Estimate", or "Your price" for the visitor's own figure).
- **Gave up:** a strong brand personality. The look is quiet on purpose, so the destination content and the plan carry the page.
- **Brand colour:** `#0F6E69`, proposed by this direction (no brand colour was supplied).
- **Reference sites the user named:** none.

Extending this direction to something not covered below means asking "which choice keeps the axis and the commitments true?" - not "what looks good here?".

## 2 Tokens

Full values, both modes, live in `frontend/index.css` - do not retype them.

| Token | Role |
|---|---|
| `--background` | page |
| `--foreground` | body text |
| `--card` | raised container fill |
| `--card-foreground` | text on card |
| `--primary` | primary action, links, selected state |
| `--primary-foreground` | text on primary |
| `--secondary` | secondary action, visitor chat bubble |
| `--muted` | quiet fill, skeletons |
| `--muted-foreground` | secondary text, VND conversion line |
| `--accent` | hover tint, active nav item |
| `--destructive` | delete, failed job, form error |
| `--warning` | over budget, estimate badge, typical weather, quota message |
| `--warning-foreground` | text on warning |
| `--success` | the changes listed in an edit reply (text); the label of a place that suits the visitor's main wish (text, on its own 10% tint) |
| `--brand` | the yellow needle of the logo (`BrandMark`), nothing else |
| `--border` | hairlines, dividers |
| `--input` | form control border |
| `--ring` | focus indicator |

Radius: `--radius: 0.75rem` (12px). Corners derive from it: controls `calc(var(--radius) - 4px)` (8px), cards `var(--radius)`, sheets and modals `calc(var(--radius) + 4px)`, chips and badges `999px`. No other literal `border-radius` in a component.

Surface kit variables (`--surface-*`, both modes) live in `frontend/index.css`.

Rules that hold everywhere:

- Every colour, radius and shadow in a component is a Tailwind utility generated from a token: `bg-card`, `text-muted-foreground`, `border-border`, `rounded-sm` / `rounded-md` / `rounded-lg`, `shadow-surface` / `shadow-raised`. A literal hex, `rgb()` or arbitrary colour (`bg-[#...]`) ignores the mode toggle and drifts on the first theme edit.
- Spacing uses Tailwind's 4px scale, which matches `--space-*` one to one (`p-4` = `--space-4` = 16px). Layout sizes read the shell tokens: `max-w-(--shell-reading)`, `h-(--shell-topbar)`.
- No component adds a CSS file or a `style` attribute for a static value.
- Both modes ship together. A component is not done until it has been looked at in dark.
- Dark mode is the `.dark` class on `<html>`. Default follows `prefers-color-scheme`; an explicit choice from the theme toggle at the bottom of the sidebar is kept in `localStorage` (same pattern as the UI language). Default with no signal: **light**.

## 3 Fonts

| Role | Family | Token | Loaded via |
|---|---|---|---|
| Display / headings | Be Vietnam Pro 600, 700 | `--font-sans` | Google Fonts, `vietnamese` and `latin` subsets |
| Body | Be Vietnam Pro 400, 500 | `--font-sans` | Google Fonts, same request |
| Mono / numerals | JetBrains Mono 400, 500 | `--font-mono` | Google Fonts; used only for times and the trip id |

Type scale (px / line height): page title 28/36 700 (`text-title`) · section title 20/28 600 (`text-xl`) · card title 16/24 600 (`text-base`) · body 16/24 400 · small 14/20 (`text-sm`) · caption and badge 12/16 500 (`text-xs`). Headings use `tracking-tight`; body stays at 0. `TITLE.page` / `TITLE.section` / `TITLE.card` in `recipes.ts` hold the heading classes.

Prices, totals, dates and temperatures use `tabular-nums` in `--font-sans` so columns line up; times (`08:00 - 09:30`) use `font-mono`. No component names a family directly: `--font-sans` and `--font-mono` in `frontend/index.css` override Tailwind's defaults, so `font-sans` / `font-mono` read them.

## 4 Surface kit

**`elevated`** - 1px hairline in `--border` plus a soft diffuse shadow, no blur, no gradient.

A container in this project is: `--card` fill, 1px `--border`, `--surface-shadow`, radius `--radius`, on the `--background` page. In code that is `SURFACE` (no padding, for a container whose content sets its own) or `CARD` (`SURFACE` + `p-5`) from `recipes.ts`; never add padding classes on top of `CARD` to cancel it.

- Components use `shadow-surface` / `shadow-raised` rather than inventing their own.
- Raised things (popovers, place-search dropdown, the account menu, the mobile chat sheet, the sidebar drawer, modals, toasts) use `shadow-raised`; nothing else does.
- Nested containers do not stack shadows: an item row inside a day card is a `--border` divider, not a second card.

## 5 Layout & density

### The app shell

Every signed-in screen sits inside this skeleton. A new screen extends it; it does not invent its own.

```
┌──────────────┬───────────────────────────────────────────┐
│ sidebar      │ main area                                 │
│ 288px        │ content column, max 1120px, centred,      │
│ logo         │ padding --space-8 (--space-4 below 640px) │
│ [Get ideas]  │ reading pages (form, plan): max 720px     │
│ My trips     │                                           │
│ ──────────── │                                           │
│ Conversations│                                           │
│  row         │                                           │
│  row (own    │                                           │
│  scroll)     │                                           │
│ ──────────── │                                           │
│ (M) name   ⚙ │                                           │
└──────────────┴───────────────────────────────────────────┘

TripPage, chat closed (main area only):
┌──────────────────────────────────────────────────────────┐
│ header: title, facts, total + budget      [Export]       │
│ Overview  [Itinerary]  Transport & stay  Checklist       │
│ ──────────────────────────────────────────────────────── │
│ the open tab's panel, full width                         │
│                                   (Ask about this plan) ◉│
└──────────────────────────────────────────────────────────┘

TripPage at ≥1280px, chat open (main area only):
┌────────────────────────────────────┬─────────────────────┐
│ plan pane (fills what is left)     │ chat panel 480px    │
│ header, tab bar, open tab's panel  │ header: title,      │
│                                    │ history, new, close │
│                                    │ thread + composer,  │
│                                    │ sticky, own scroll  │
└────────────────────────────────────┴─────────────────────┘

ChatPage (main area only, edge to edge, no padding, no card):
┌──────────────────────────────────────────────────────────┐
│ header: conversation title (section title), no rule      │
├──────────────────────────────────────────────────────────┤
│ thread, full width, own scroll                           │
├──────────────────────────────────────────────────────────┤
│ composer pill, no rule above                             │
└──────────────────────────────────────────────────────────┘
```

| Region | Size | Fill / edge |
|---|---|---|
| Sidebar | 288px (`w-72`), full viewport height, sticky; below 1024px a drawer opened from a menu button, over a `--foreground` 40% backdrop | `--card`, `--border` right edge |
| Mobile top bar (<1024px) | `--shell-topbar` (56px), sticky: menu button + logo, the location chip at the right | `--background`, `--border` bottom edge, no shadow |
| Main area | right of the sidebar; content column max `--shell-content` (1120px), centred, padding `--space-8` (`--space-6` from 640px, `--space-4` below) | `--background` |
| Reading column | max `--shell-reading` (720px) | forms (the TripPage plan pane is not capped) |
| Trip chat panel (≥1280px) | `--shell-chat-panel` (480px), sticky, full height; exists only while the chat is open, as a second grid column that pushes the plan narrower (it never covers the plan); closed from the ✕ in its header, which hands focus back to the chat button. Closing only hides the chat, so a reply in flight still lands and applies its plan change; the next open starts a new chat. On TripPage the main area widens to `--shell-trip` from 1280px, and the plan pane fills it while the chat is closed | `--card`, surface kit |
| Mobile chat sheet (<1280px) | 85vh bottom sheet with the same header as the panel | `--card`, `--surface-shadow-raised`, top radius `calc(var(--radius) + 4px)` |
| Chat button (TripPage) | 48px "Ask about this plan" pill fixed bottom-right on every screen size; it opens the panel (≥1280px) or the sheet, and hides while the panel is open | `BUTTON.primary`, `shadow-raised` |
| Signed-out top bar (NamePage, unknown path) | 56px: logo + EN/VI + theme, no sidebar | `--background`, `--border` bottom edge |

Sidebar, top to bottom:

- Logo, links to `/`: `BrandMark` (the compass of `public/favicon.svg`, 24px) and the app name at 20/28 700 `tracking-tight` (`text-xl`).
- **Get ideas**: the one primary button, full width, links to `/chat` and always starts an empty chat. There is no separate "New chat" or "New trip" button in the sidebar; a trip is started from the "New trip" button on HomePage or from a suggestion card.
- **My trips**: a nav row, `--accent` fill when active. It is the only nav row; the dashboard is opened from the footer's settings menu.
- **Conversations**: a 12px `--muted-foreground` label, then the visitor's conversations newest first, each a row with no icon: the title (16px 500) on one line, truncated with an ellipsis, min 44px; the open one has `--accent` fill. On hover (always on touch screens) a 36px `ellipsis-vertical` icon button at the right of the row (hovering it, or having its menu open, keeps the whole row in its `--accent` hover fill) opens a raised menu (padding `--space-1`, 32px items) to the right of the button with top edges aligned (4px gap), flipping to the button's left when the viewport has no room on the right. The menu starts with the update time "HH:MM DD/MM/YYYY" (12px `--muted-foreground`, Vietnam time) above a `--border` rule, then Rename (opens the confirm dialog with a "Conversation name" field prefilled and selected; Enter or "Save name", a primary button, saves; empty disables saving) and Delete (in `--destructive`, asks through the confirm dialog). Only this list scrolls. No tabs.
- Footer, above a `--border` rule, one row: a 36px `--accent` circle with the name's first letter, the name (16px 500, truncated), and a 36px `settings` icon button at the right. The button opens a raised menu (the conversation menu's look and placement: right of the button, flipping left or shifting up when there is no room) with four items: "Dashboard" (`gauge`, a link, first), the other UI language ("Tiếng Việt" / "English", `languages` icon), the theme switch labelled with the theme it switches to ("Dark" / "Light", `moon` / `sun`) and "Switch name" (`log-out`). The dashboard has no nav row of its own. Language and theme keep the menu open; Escape or a press outside closes it. The visitor's city and weather are a weather chip with a 16px `map-pin` at the right of the page header on HomePage and ChatPage from 1024px, and at the right of the mobile top bar below it; never in the sidebar.

| Page (`frontend/src/pages/`) | Layout inside the main area |
|---|---|
| NamePage | single card, max 420px, centred vertically; signed-out top bar |
| HomePage | "My trips" title with, at its right, the location chip (from 1024px) and a "New trip" primary button (it opens the trip form in a modal, `NewTripDialog`: reading-column wide, max viewport height minus 32px, its own scroll, a sticky header with the "Plan a new trip" section title and a close icon button; Escape closes it and the form starts fresh on every open), then a grid of trip cards (3 columns ≥1280, 2 ≥640, 1 below). Conversations are not repeated here; they live in the sidebar |
| NewTripPage | reading column with the TripForm card, opened from a suggestion card or a chat draft; "Starting from" defaults to the visitor's current city (IP lookup, see the location chip), else Hà Nội, when the draft has no origin, and follows the city if it arrives while the field is untouched; the "Not sure where? Get ideas" link sits above the destination field; a suggestion card's length fills the end date from the start date, or shows as "Suggested: n days" (help text) under the date fields when there is no start date |
| ChatPage | fills the whole main area edge to edge, as sketched: no outer padding, no card around the thread, no "New chat" button. The header holds the conversation title and, at its right from 1024px, the location chip. While the thread is empty the composer sits in the middle (see the chat welcome panel). Suggested destinations are one numbered comparison list in the thread |
| TripPage | as sketched: the chat starts closed and the plan fills the main area. The plan header (title, destination, dates, travelers, total, budget, Export at its right) always shows above the tab bar: Overview (in this order: summary, warnings, Weather, Good to know, Travel style, rate line; the tab carries a warning dot while there are warnings. Weather is a totals line "14-23 °C · 12 mm" over the days that have weather, with the "Typical" badge when any day is typical, then one weather chip per day that wraps from 640px and scrolls sideways below it; absent when no day has weather. Good to know is `plan.tips` as a bulleted list, max 65ch, or the `--muted-foreground` line "No tips for this trip yet." for plans without tips. Travel style is the trip's styles as `BADGE.muted` items, absent when there are none. Each part is a card title (16px 600) over its content, `--space-6` apart), Itinerary (every day stacked, one tab for all days), Transport & stay, Checklist; only the open tab's panel renders. The open tab is `?tab=overview|itinerary|transport|checklist` (replaced, not pushed, on a switch), default and fallback Itinerary; an empty Checklist tab, or an empty part of Transport & stay, shows one `--muted-foreground` line. Every open of the chat, and its "New chat" button, starts an empty chat; the conversation is created on the first send, so opening and closing creates nothing. The history menu reopens any of the visitor's conversations (all of them, not only this trip's), and messages sent from it still carry this trip. While `queued` / `researching` / `planning` the plan pane shows the progress card above the tabs (no tabs before the first plan); the chat is disabled while the first plan is being made, and stays usable during a re-plan |

- **Where a new component goes by default:** inside the plan pane or reading column, full width, stacked with `--space-6` between sections - never a new panel beside the chat panel.
- **What a new screen must reuse:** the sidebar and main area are fixed; a screen owns only what is inside the main area.
- **Nav pattern:** the sidebar is the only navigation. A new destination is one more nav row under My trips, or an item in the footer's settings menu when it is a tool rather than a place to work (the dashboard), never a second nav bar, a tab strip, or a second primary button. The plan's section tabs on TripPage are content inside one page, not navigation; so are the dashboard's two tabs (Overview, Ontology, kept in `?tab=`). No other page has a tab bar.

### Density and spacing

- **Density: 5** - item rows min 56px tall, card padding `--space-5`, form fields 44px tall, chat bubbles padding `--space-3` / `--space-4`.
- **Spacing scale:** `--space-1` to `--space-12` in `frontend/index.css` (4, 8, 12, 16, 20, 24, 32, 48 px). Section gaps `--space-6`, inside a card `--space-4`, between form fields `--space-4`, between a label and its field `--space-2`.
- **Breakpoints:** Tailwind's `sm` 640px (phone to tablet), `lg` 1024px (sidebar fixed instead of a drawer), `xl` 1280px (trip chat panel beside the plan instead of a sheet).
- **Conventions preserved from the existing app:** none, this is new.
- Below 640px a price that sits right of a title (plan item, transport option, stay, checklist) moves under the title, left-aligned with it, so the title keeps the full row width.
- Body text stays under ~70 characters per line; Vietnamese strings run about 20% longer than English, so buttons never get a fixed width.

## 6 Motion

- **Frequency decides whether to animate at all.** Sending a chat message, typing, switching plan tabs and toggling a checklist item get **none**. Occasional UI (place-search dropdown, account menu, sidebar drawer, mobile chat sheet, toasts, modals) may.
- **Durations:** press feedback 120ms · tooltips and dropdowns 150-200ms · sheet, drawer and modal 250ms. Nothing in UI over 300ms. The animations are tokens in `frontend/index.css`: `animate-pop-in` (dropdowns, menus), `animate-dialog-in`, `animate-sheet-in`, `animate-drawer-in`, `animate-breathe` (progress pulse).
- **Easing:** `cubic-bezier(0.2, 0, 0, 1)` (`ease-standard`) on enter and feedback; exit at 70% of enter. Never `ease-in`.
- **Animate `transform`, `opacity` and colour only.** `transition duration-120 ease-standard`, never `transition-all`.
- **Press:** `active:scale-[0.97]` on buttons (`active:scale-[0.99]` on clickable cards), without reflowing a sibling.
- **Enter from `scale(0.95)`** with opacity 0, never `scale(0)`. The sheet enters with `translateY(100%)`, the sidebar drawer with `translateX(-100%)`.
- Streaming chat text appears as it arrives with no per-token fade. Until the first token or card arrives, the reply shows a thinking line: a 28px `--accent` circle with a 16px `sparkles` icon and "Thinking..." in 14px 500 `--muted-foreground`, both pulsing with `animate-breathe`. Once the backend reports `progress` steps (`ChatProgress`), the line becomes the list of steps beside the same circle: each done step has a 16px `--primary` dot with a 12px `check` and its label in 14px `--muted-foreground`; the running step has a pulsing `--primary` dot and its label in 14px 500 `--foreground`, pulsing; a step's detail (a search query) sits under its label in 12px `--muted-foreground`, truncated. When the text or a card starts, the list collapses to one 14px `--muted-foreground` line, a 16px `--primary` `check` and "N steps done", above the reply; it goes with the streaming reply when the saved message replaces it. The job progress card pulses its current step with the same opacity 0.6 to 1 loop at 1.2s. Both are off under `prefers-reduced-motion: reduce`.
- The one exception to "sending gets no motion": the first message of an empty ChatPage slides the composer from the middle to the bottom, 250ms `ease-standard`, `transform` only (Web Animations API, skipped under `prefers-reduced-motion: reduce`). It happens once per chat.
- Hover feedback is colour, opacity, or border. Tailwind v4's `hover:` already applies only on devices that can hover.

## 7 Component recipes

Written in tokens and states. The shared ones (button, card, badge, banner, field, input, empty state, skeleton, titles) exist as Tailwind class strings in `frontend/src/styles/recipes.ts`; use those constants instead of retyping the classes. Anything not here follows section 1.

| Component | Fill | Border / radius | Size | States |
|---|---|---|---|---|
| Button, primary | `--primary`, text `--primary-foreground` | none, 8px | height 44px, padding 0 `--space-5`, 16/24 600 | hover opacity 0.9 · active `scale(0.97)` · focus-visible 2px `--ring` at 2px offset · disabled opacity 0.5, no pointer |
| Button, secondary | `--secondary`, text `--secondary-foreground` | none, 8px | as primary | hover `--accent` fill · rest as primary |
| Button, ghost | transparent, text `--foreground` | none, 8px | height 36px, padding 0 `--space-3` | hover `--accent` fill |
| Button, destructive | `--destructive`, text `--destructive-foreground` | none, 8px | as primary | used only inside the delete confirms (trip, conversation) |
| Card / panel | `--card`, text `--card-foreground` | per section 4, `--radius` | padding `--space-5` | clickable trip card: hover border `--input`, active `scale(0.99)` |
| Input, select, date | `--card` | 1px `--input`, 8px | height 44px, padding 0 `--space-3` | focus ring · error 1px `--destructive` border + 14px message in `--destructive` below · disabled `--muted` fill |
| Place search | input as above + dropdown | dropdown `--popover`, `--surface-shadow-raised`, `--radius` | max 10 rows, 48px each: place name 16px, country 14px `--muted-foreground` | highlighted row `--accent` · empty "No places found" in `--muted-foreground` |
| Choice chip (travel style) | off: `--card`, 1px `--input` · on: `--accent`, 1px `--primary`, text `--accent-foreground` | 999px | height 36px, padding 0 `--space-4` | on adds a 16px check icon before the label · below the travel style chips a 14px `--muted-foreground` line (min two lines tall) shows the hovered or focused style as "**Name:** description" (the name in `--foreground` 500), and a prompt before any is touched; each checkbox carries its description as `aria-describedby`. The trip request has no group or conversation field, and the trip is not linked to a conversation; transport and hotel are each a radio pair "let the AI choose" / "I have one" in the trip form |
| Tab bar (`Tabs`; `PlanTabs` on TripPage, the dashboard's two tabs) | none, `--border` bottom rule under the row | active tab: 2px `--primary` bottom border, text `--primary` | `tablist` "Plan sections", tabs min 44px, padding 0 `--space-4`, 16px 500 `--muted-foreground`; the row scrolls sideways on phones; Overview shows an 8px `--warning` dot (and ", has warnings" for screen readers) while the plan has warnings | hover text `--foreground` · arrow keys, Home and End move between tabs (roving focus) · no motion |
| Ontology graph (`OntologyGraph`) | `--card`, 1px `--border` (`SURFACE`); nodes by group: request `--muted`, trip `--secondary`, shared `--accent`, each with its paired text token; edges `--input`, edge labels 12px `--muted-foreground` on `--card` | nodes `--radius` small | read-only canvas, 384px tall on phones, 512px from 640px, drag to pan, Ctrl + wheel to zoom; it is `aria-hidden` and holds no tab stop. Below it the same nodes as `BUTTON.ghost` buttons with `aria-pressed`: the way in for keyboards and screen readers, and the largest targets on phones | selected node: `--primary` border and outline, its button `--accent` |
| Ontology details (`NodeDetails`), data view (`DataView`) | card | per section 4 | beside the graph from 640px, below it on phones: name, type, then label over value rows, then the links in words. A destination starts with its real trips, days and cost per person, and the cost says whether it was paid or planned and whether travel is in it. The data view adds a search field above; choosing a node loads its neighbours into the graph | nothing chosen: one line of help · more links than shown: says so · failed load: `Failure` with a retry |
| Chat history menu (`ChatHistoryMenu`) | raised menu, the conversation menu's look (padding `--space-1`, `shadow-raised`) | `--radius` | a 36px `history` icon button "Chat history" in the trip chat header, next to a 36px `square-pen` "New chat" and the ✕; the menu is 288px wide, max 60vh with its own scroll, one row per conversation newest first: the title (14px 500, truncated, "Untitled chat" when none) over the update time (12px `--muted-foreground`) | the open conversation has `--accent` fill · loading, error and "No chats yet" lines · in the sheet it lives inside the dialog so it stays clickable · focus moves to the first row on open and back to the button on a pick · scrolling the list keeps it open; Escape closes only the menu, not the sheet |
| Day card | card | per section 4 | header row: date (section title) + weather chip; item rows below with `--border` dividers | - |
| Plan item row | none (inside day card) | top 1px `--border` | min 56px; time in `--font-mono` 14px `--muted-foreground` · 20px category icon · title 16px 500 · price right-aligned | `status` booked / paid as a badge after the title · a transport item with a `getting_there` line shows it under the location in 14px `--muted-foreground` with the 16px mode icon |
| Price | text `--foreground`, tabular | - | abroad: local amount first, VND below in 14px `--muted-foreground` (`≈ 1.250.000 ₫`) | source: price is a `--primary` link with a 14px external icon · estimate: price + "Estimate" badge, or "~" before the price where the caller asks for it (`estimateStyle="symbol"`, every tab of the plan; chat cards keep the badge) · visitor (basis `visitor`, the price typed in the trip form): price + "Your price" `BADGE.secondary` |
| Badge | estimate and typical weather: `--warning` / `--warning-foreground` · booked: `--secondary` · paid: `--accent` · Your price (visitor basis): `--secondary` | 999px | height 22px, padding 0 `--space-2`, 12/16 500 | - |
| Weather chip | `--muted`, text `--foreground` | 999px | icon + "14-23 °C · 2 mm"; "Typical" badge when `basis` is `typical` | - |
| Location chip (`LocationBanner`, `HeaderLocation`) | weather chip look: `--muted`, text `--foreground` | 999px | min 28px, padding 0 `--space-3`, 16px `map-pin` + "city · 28 °C · Clear" in 14px tabular, one line, truncated; `role="status"`, labelled "Your location" | renders nothing while loading or when the IP lookup or `GET /weather/current` fails; city only when the weather is missing |
| Warning banner (over budget, quota) | `--warning`, text `--warning-foreground` | 1px `--warning-foreground` at 30% opacity, `--radius` | padding `--space-4`, 20px alert icon; over budget states the amount ("Over budget by 2.400.000 ₫") | quota banner carries the reset time |
| Transport & stay tab, the legs (`TransportOptions`) | one card per leg, 1px `--border` | `--radius` | only the chosen option of each leg, in the order Getting there, Getting back, Getting around; the leg (card title) is followed by its day in `--muted-foreground` (" · Sat, 20 Dec"); in the card: mode icon, times "06:30 → 13:00" (`+1` when it lands the next day) in `--font-mono` 14px `--muted-foreground`, summary 16px 500, then mode · duration in 14px `--muted-foreground`, price right-aligned with an estimate written as "~120.000 ₫" | no badges, no pros/cons, no switch hint; switching is still done from chat |
| Transport & stay tab, the stay; Checklist tab | one list card | per section 4 | Stay (below the legs, under the card title "Stay"): only the chosen stay, as check-in → check-out day (14px `--muted-foreground`), name, then area · nights x rooms, price per night right-aligned · Checklist: done icon, label, price | no "Chosen" badge, no hint line about the chat; estimates show "~" |
| Job progress card | card | per section 4 | 3 steps (queued, researching, planning) as a row of dots + labels | current step `--primary` + pulse · done check `--primary` · failed: `--destructive` text + Retry primary button |
| Sidebar row (nav, conversation) | none; active or hover `--accent`, text `--accent-foreground` when active | 8px | nav min 36px, conversation min 44px, padding `--space-2` `--space-3` | - |
| Chat bubble | assistant: none, text `--foreground` on the panel · visitor: `--secondary`, text `--secondary-foreground`, right-aligned | 12px, the corner nearest the sender 4px | max 85% of thread width, padding `--space-3` `--space-4` | plan-change result shows a 14px "Plan updated" line in `--primary` below the reply |
| Cited answer (`CitedText`) | none | - | an `advice` answer (web search): each `[n]` the model wrote is a 500 `--primary` link to `metadata.sources[n]` (new tab, `aria-label` "Source n: title"); a number with no source stays text. The list of sources is only in the action bar | hover underline |
| Message action bar (`MessageActions`) | none | - | below every saved assistant message with text (never while streaming), a `toolbar` labelled "Message actions": 36px `BUTTON.icon` buttons with 20px `copy`, `thumbs-up`, `thumbs-down`, then, only when the answer has sources, a ghost "Sources (k)" button with `link`. Sources opens a list below (closed by default): `[n]` in `--muted-foreground`, the title (else the hostname) as a 14px `--primary` link with a 16px `external-link`, the hostname in `--muted-foreground` | copy: icon `check` and label "Copied" for 1.5 s, unchanged when the clipboard refuses · thumbs: `aria-pressed`, pressed in `--primary`, pressing again clears · no motion |
| Feedback dialog (`FeedbackDialog`) | `ConfirmDialog`: `--card`, `--border`, `shadow-raised` | `calc(var(--radius) + 4px)` | opens on thumbs-down; title "What went wrong?", one reason as radio chips (`CHECKBOX_CHIP` look: Wrong information, Off topic, Missing details, Unreliable source, Other); a note textarea appears only while Other is checked; Cancel secondary and Send primary | Send disabled until a reason is picked · Cancel or Escape closes and clears the thumbs-down · sent: the dialog closes and a 14px `--muted-foreground` "Thanks for your feedback" line shows under the bar. Feedback is not stored yet (`submitFeedback` is a stub) |
| Chat composer | pill `--muted`, no border, no shadow; it floats over the thread (sticky at the bottom of the thread's scroll area) with a transparent surround, so messages scroll behind it and fade out (a `from-transparent` to page-fill gradient, 24px above the pill down to the strip); the disclaimer strip below it has the page fill (`--background` on ChatPage, `--card` in the trip chat panel). On ChatPage the pill is 50% of the main area wide from 640px, centred; full width in the trip panel and on phones | `999px` pill on one line; once the text wraps, `calc(var(--radius) + 4px)` with the text on top and the buttons in a row below, until the text is cleared | single line: `plus` (attach), textarea, ghost model picker (the conversation's model label or "Auto" + `chevron-down`, hidden while the composer is under 448px wide, a container query on the pill wrapper; it opens a raised menu upward with "Auto" then the models of `GET /models`, the current one checked), `mic`, send (40px round `--primary`, 20px `arrow-up`, `BUTTON.iconPrimary`). Wrapped: textarea (grows to 200px) with a `maximize-2` / `minimize-2` toggle at its top right that grows it to 40-60dvh, then `plus` left and model, mic, send right. Attach and mic are `aria-disabled` with a "Coming soon" tooltip until the backend supports them; so is the model picker when `GET /models` returns no models. Disclaimer 12px `--muted-foreground`, centred | focus-within: 3px `--ring` 30% halo, painted above the disclaimer strip · disabled 60% opacity, with the quota message when `quota_exhausted` |
| Chat welcome panel | none | - | shown while the thread is empty and the chat is enabled, enters with `animate-pop-in`: 80px `--accent` circle with the 48px `BrandMark` (the app logo) and an 8px `--accent` 40% halo, title, one 16px `--muted-foreground` line. **ChatPage (discovery):** the title block sits just above the composer and the composer sits in the middle of the main area; under the composer, at the composer's width, the example prompts are a list (`aria-label` "Example questions"), one per row: min 44px, padding 0 `--space-3`, 20px `--muted-foreground` topic icon (`search`, `bed-double`, `compass`, `plane`, `calendar-days`), the prompt in 14px on one line (truncated, full text in `title`), a 16px `arrow-up-right` shown on hover, `--border` dividers between rows; the disclaimer stays at the bottom. On the first send the list goes and the composer slides down to the bottom (see section 6). **Trip panel:** centred in the thread, section title, then example prompts as cards that send on click: `--card`, 1px `--border`, `--radius`, padding `--space-3`, a 36px `--muted` circle with a 20px topic icon (`cloud-sun`, `bed-double`, `train-front`), the prompt in 14px, a 16px `arrow-up-right` shown on hover, 1 column | row hover: `--accent` fill, `--primary` icon · card hover: `--input` border, `--accent` fill, icon circle turns `--card` with a `--primary` icon · active `scale(0.99)` |
| Suggestion list (`SuggestionList`, `SuggestionCard`) | none, not cards | a `--border` divider between places, `--space-5` above and below it | section title "Compare n places" (none for a single place), then a numbered list. Each place: number and name (card title) with the country in 14px `--muted-foreground`, the fit label, up to four bulleted lines (Scenery, Relaxation, Experiences, Downside, the label 500), "A good fit if ..." in 14px `--muted-foreground`, one 14px 500 line "4 days · ~₫3,500,000/person (estimate) · Best: Dec-Mar", when the place matches stored real trips one 14px `--muted-foreground` tabular line "From real trips (4): about ₫3,900,000/person, 3-4 days" (it says when the cost was only planned or leaves travel out, and drops the cost when unknown), up to 3 source links (14px `--primary`, truncated, external icon), "Plan this trip" primary button (carries the place and the days to the form). Below the list, "Best place for each need": a two-column table (need, one or two places joined with " / ") with `--border` dividers and no fill | fit label: `BADGE.success` when it suits the main wish, `BADGE.warning` when it leans another way, always with its text, wrapping · no comparison lines (older messages): the "why it fits" text and muted highlight badges instead · an absent field leaves no empty line · a table row only names places in the list; no row left: no table · no source: "No source for this suggestion yet" in 14px `--muted-foreground` |
| Questionnaire card (`DiscoverQuestionnaire`) | card | per section 4 | "Question n of 6" in 12px `--muted-foreground` over a 6-segment bar (`--primary` answered, `--muted` the rest), the question as card title, then choice chips (step 1 checkboxes, steps 2-6 single-choice `aria-pressed` chips), a typed field with an OK secondary button on steps 2-5, a notes textarea on step 6; footer above a `--border` rule: Back and Skip ghost, "Suggest now" primary at the right | done: "Your answers" list, question in `--muted-foreground`, answer 500; done with no answer renders nothing (the message text shows alone) |
| Booking dates card (`BookingDates`) | `--card`, 1px `--border`, no shadow | 8px | padding `--space-4`; tickets start with a "Round trip" switch (`role="switch"`, 44px hit area, a 44×24px track: `--primary` when on, `--muted` with a 1px `--input` border when off, a `--card` thumb with `shadow-surface`), on by default unless the backend prefilled one way; then the place fields side by side from 640px (origin + destination for tickets, "Place to stay" for hotels), the date fields side by side (check-in / check-out, or depart / return; return hidden while one way), all prefilled from `metadata.prefill`; "Search" primary | checked before sending (a round trip needs a return), the error as a 14px `--destructive` line; switching to one way clears the return; after sending: a summary card (`BookingSummary`: `CARD`, the destination or "Flight tickets" / "Hotels" as card title, 14px `--muted-foreground` fact lines with 16px `map-pin` (route) and `calendar-days` (dates, "One way" or the nights), a footer above a `--border` rule with 16px `calendar-check` + "Searched with these choices"); a card closed before cards kept their choices shows the one line 16px `calendar-check` + "Dates sent" |
| Card slider (`CardSlider`) | none | - | 14px `--muted-foreground` title and a dates line, previous / next icon buttons from 640px; cards 288px wide (max 85%) in one row that scrolls sideways and snaps to a card | scroll is instant under `prefers-reduced-motion: reduce` |
| Hotel card, ticket card (`HotelCard`, `FlightCard`) | card | per section 4 | name or carrier (card title), 14px `--muted-foreground` meta lines with icons (area and stars, or mode, route and duration), price per night or "from" price, highlights as muted badges, "View on <site>" `--primary` link at the bottom, then a "Use for this trip" secondary button that fills the composer with the change and sends nothing | no price: "No price shown" line · no trip open, or its chat disabled: no button |
| Trip form in chat (`ChatTripForm`) | `--card`, 1px `--border`, no shadow | 8px | padding `--space-4`; the trip form prefilled from the chat with Create and Cancel | created: progress, then a link to the trip; canceled: a card with the trip facts |
| Empty state | none | - | 48px icon in `--muted-foreground`, one 16px line, one primary button | - |
| Skeleton | `--muted` | `--radius` | matches the block it replaces | no shimmer; static fill |

- **Focus is visible on every interactive element** - 2px `--ring` at 2px offset (set once in the base layer of `frontend/index.css`).
- Icons from Lucide only (the one exception is the logo, `BrandMark` in `src/layout`, drawn with `--primary` and `--brand`), 20px in rows and buttons, 16px inside chips and badges, 1.75px stroke. Category icons: transport `bus` / `plane` / `train-front` / `car` by mode, accommodation `bed-double`, food `utensils`, shopping `shopping-bag`, service `ticket`, sightseeing `camera`. Never emoji as an icon.
- Money is formatted with `Intl.NumberFormat` in the UI locale (`en` or `vi`) and the price's own currency; code never converts a `source` price for display except the `≈` VND line.
- **Tailwind wiring:** the custom properties in `frontend/index.css` are registered with Tailwind v4 in its `@theme inline` block (colours, radius, shadows, motion); a new token needs a line there before a utility can use it.

## 8 Do not

- Do not add a colour that is not a token. Trip categories are told apart by icon, not by colour; there are no chart or category colours in this palette.
- Do not use `--primary` for decoration (headers, backgrounds, illustrations). It marks actions, links, the chosen option and the current step.
- Do not use `--destructive` for over budget or typical weather; those are `--warning`. Red is for delete, failure and form errors.
- Do not show a price without its basis, and do not render a source link the plan does not have.
- Do not hardcode a radius, a shadow, or a font family (`rounded-[...]`, `shadow-[...]`, `font-[...]`) - `rounded-sm/md/lg`, `shadow-surface/raised` and `font-sans/mono` exist for it. The one exception is the 4px sender corner of a chat bubble.
- Do not stack a shadowed card inside a shadowed card.
- Do not add a second nav, a top-bar nav on wide screens, or tabs in the sidebar. The sidebar is the only navigation; the trip chat panel is the only other side region and exists only on TripPage.
- Do not add a CSS file, a CSS module or a `<style>` block (the one exception is the graph library's own `@xyflow/react/dist/base.css`, imported in `OntologyGraph.tsx` so it loads only with the Ontology tab); new tokens go in `frontend/index.css` with a matching `@theme inline` line, everything else is a utility class.
- Do not set fixed widths on text containers; Vietnamese labels must fit.
- Do not hardcode UI text in components; every string comes from `en.json` / `vi.json`.
- Do not write comments in `frontend/index.css`.
- Do not ship a component that only works in light mode.
- Do not animate a high-frequency or keyboard-triggered action, use `transition: all`, `ease-in`, or a `scale(0)` entrance.
- Do not introduce a second UI library, icon set, or type scale.
- Do not use pure `#000` as text or `#fff` as a dark-mode surface.
- Do not use purple, gradients, or glass blur; this direction is flat-coloured with soft elevation by decision. The one exception is the chat fades: on ChatPage the header is sticky inside the thread's scroll area with a 24px `from-background` to transparent fade below it, and the composer has the matching fade above it, so messages scrolling under either do not end in a hard edge.

## 9 Verification

A UI change is acceptable when these pass:

```bash
node .agents/skills/ui-planning/scripts/contrast-check.mjs frontend/index.css --pair warning-foreground:warning
cd frontend && npm test && npm run lint && npm run build
```

- Contrast: every text pair ≥ 4.5:1 in **both** modes. A `ring` below 3:1 is a failure.
- Grep before declaring done: `frontend/src` for `#` colours and `rgb(` (the `recipes.test.ts` check also fails on these and on any `.css` file under `src/`), and `frontend/index.css` for `/*`. Both should return nothing.
- Both modes and both UI languages rendered and looked at, at 375px and 1280px wide.
