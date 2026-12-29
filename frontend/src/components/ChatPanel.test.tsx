import { screen, waitFor, within } from "@testing-library/react";
import { HttpResponse, http } from "msw";
import { describe, expect, it, vi } from "vitest";
import { apiUrl } from "../api/client.ts";
import type { Message } from "../api/api.types.ts";
import { DOMESTIC_TRIP_ID, HOTEL_CARDS, LIGHTNING_MODEL, SEED_CONVERSATION_ID } from "../mocks/fixtures.ts";
import { mockDb } from "../mocks/mockDb.ts";
import { server } from "../mocks/server.ts";
import { addDays, formatDateRange, formatDay, todayInVietnam } from "../format/dates.ts";
import { fakeIpLocation } from "../test/ipLocation.ts";
import { openTripChat } from "../test/openTripChat.ts";
import { renderApp } from "../test/renderApp.tsx";

const composer = () => screen.getByRole("textbox", { name: "Message" });

// A chat reply made of the given SSE frames; holdMs keeps the stream open after them
function sseResponse(frames: string[], holdMs = 0) {
  const encoder = new TextEncoder();
  const body = new ReadableStream<Uint8Array>({
    async start(controller) {
      for (const frame of frames) controller.enqueue(encoder.encode(frame));
      if (holdMs > 0) await new Promise((resolve) => setTimeout(resolve, holdMs));
      controller.close();
    },
  });
  return new HttpResponse(body, { headers: { "Content-Type": "text/event-stream" } });
}
const LIGHTNING = LIGHTNING_MODEL;
const VNEXPRESS = { n: 1, title: "VnExpress", url: "https://vnexpress.net/a" };
// The seeded conversation, as the mock server keeps it
const seeded = () => mockDb.conversations.find((c) => c.id === SEED_CONVERSATION_ID) ?? expect.unreachable("no seeded conversation");
// A ticket dates card and the prefill the backend gives it
const FLIGHT_CARD = { kind: "flight", status: "need_dates", query: "flights to Hue" };
const FLIGHT_PREFILL = { origin: "Hà Nội", destination: "Huế", trip_type: "round_trip" };

// Ask the chat to plan a trip and wait for the form it answers with
async function askToPlan(user: ReturnType<typeof renderApp>["user"]) {
  await screen.findByText(/five places that fit a cool/);
  await user.type(composer(), "tạo plan trip cho tôi{Enter}");
  await screen.findByRole("combobox", { name: "Destination" });
}

// Add a saved assistant message to the seeded conversation; metadata is unknown so a broken row can be stored
function addMessage(intent: Message["intent"], metadata: unknown, content = "") {
  mockDb.messages.push({
    id: crypto.randomUUID(),
    conversation_id: SEED_CONVERSATION_ID,
    role: "assistant",
    content,
    intent,
    metadata: metadata as Message["metadata"],
    created_at: new Date().toISOString(),
  });
}

// Record the JSON bodies of POST /chat; call stop() at the end of the test
function watchChatBodies() {
  const bodies: Record<string, unknown>[] = [];
  server.events.on("request:start", ({ request }) => {
    if (request.method === "POST" && new URL(request.url).pathname.endsWith("/chat")) {
      void request.clone().json().then((body) => bodies.push(body as Record<string, unknown>));
    }
  });
  return { bodies, stop: () => server.events.removeAllListeners() };
}

// Open a fresh chat, ask for ideas and wait for the questionnaire card at question 1
async function openQuestionnaire(user: ReturnType<typeof renderApp>["user"]) {
  await screen.findByRole("heading", { name: "Where would you like to go?" });
  await user.type(composer(), "Where should I go?{Enter}");
  return screen.findByRole("region", { name: "A few questions about your trip" });
}

// Wait until the streamed reply is swapped for the saved message; a results card has no id while it
// streams, so the card found before the swap leaves the document
const replySaved = () => waitFor(() => expect(screen.queryByText(/steps? done$/)).not.toBeInTheDocument());

// The saved questionnaire card of the newest conversation
const savedCard = () => mockDb.messages.findLast((m) => m.metadata !== null && "kind" in m.metadata && m.metadata.kind === "questionnaire");

describe("ChatPanel", () => {
  it("streams_tokens_into_one_assistant_message", async () => {
    mockDb.tokenGapMs = 5;
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    await user.type(composer(), "Any tips for packing?{Enter}");
    expect(composer()).toHaveValue("");
    expect(await screen.findByText(/^Good question\./)).toBeInTheDocument();
    expect(await screen.findByText(/Bring a light jacket for the evenings\.$/)).toBeInTheDocument();
    await waitFor(() => expect(screen.getByRole("log")).toHaveAttribute("aria-busy", "false"));
    expect(screen.getAllByText(/^Good question\./)).toHaveLength(1);
    expect(mockDb.messages.at(-1)).toMatchObject({ role: "assistant", intent: "advice", metadata: null });
  });

  it("message_over_4000_chars_cannot_be_sent", async () => {
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    await user.click(composer());
    await user.paste("a".repeat(4001));
    expect(screen.getByText("Messages can be at most 4000 characters (4001 now).")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send" })).toBeDisabled();
  });

  it("empty_discovery_chat_puts_the_composer_above_one_row_per_example", async () => {
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    const examples = screen.getByRole("list", { name: "Example questions" });
    expect(within(examples).getAllByRole("button")).toHaveLength(5);
    expect(composer().compareDocumentPosition(examples) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await user.type(composer(), "Where should we go in December?{Enter}");
    await waitFor(() => expect(screen.queryByRole("list", { name: "Example questions" })).not.toBeInTheDocument());
  });

  it("shows_thinking_until_the_first_token_arrives", async () => {
    mockDb.tokenGapMs = 200;
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.type(composer(), "Is December cold in Hà Nội?{Enter}");
    expect(await screen.findByText("Thinking...")).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText("Thinking...")).not.toBeInTheDocument(), { timeout: 2000 });
  });

  it("shows_each_step_then_collapses_when_text_starts", async () => {
    mockDb.tokenGapMs = 150;
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.type(composer(), "Is December cold in Hà Nội?{Enter}");
    expect(await screen.findByText("Checking the question")).toBeInTheDocument();
    expect(await screen.findByText("Searching the web")).toBeInTheDocument();
    expect(screen.getByText("Is December cold in Hà Nội?", { selector: "li span" })).toBeInTheDocument();
    expect(await screen.findByText("4 steps done", {}, { timeout: 2000 })).toBeInTheDocument();
    expect(screen.queryByText("Checking the question")).not.toBeInTheDocument();
  });

  it("unknown_step_shows_the_generic_label", async () => {
    server.use(http.post(apiUrl("/chat"), () => sseResponse(['event: progress\ndata: {"step":"brand_new_step","detail":null}\n\n'], 3000)));
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.type(composer(), "hello{Enter}");
    expect(await screen.findByText("Working")).toBeInTheDocument();
  });

  it("error_after_steps_shows_the_banner_not_the_steps", async () => {
    const frames = [
      'event: progress\ndata: {"step":"checking_message","detail":null}\n\n',
      'event: progress\ndata: {"step":"understanding_request","detail":null}\n\n',
      'event: error\ndata: {"code":"llm_unavailable","message":"busy"}\n\n',
      "event: done\ndata: {}\n\n",
    ];
    server.use(http.post(apiUrl("/chat"), () => sseResponse(frames)));
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.type(composer(), "hello{Enter}");
    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.queryByText("Understanding the request")).not.toBeInTheDocument();
  });

  it("empty_chat_shows_welcome_and_example_sends_it", async () => {
    const { user } = renderApp("/chat");
    expect(await screen.findByRole("heading", { name: "Where would you like to go?" })).toBeInTheDocument();
    expect(screen.getByText(/Results are for reference only/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "How much is a Bà Nà Hills ticket right now?" }));
    await waitFor(() => expect(mockDb.messages.some((m) => m.content === "How much is a Bà Nà Hills ticket right now?")).toBe(true));
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Where would you like to go?" })).not.toBeInTheDocument());
  });

  it("suggestion_card_plan_this_trip_opens_prefilled_form", async () => {
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const buttons = await screen.findAllByRole("button", { name: "Plan this trip" });
    await user.click(buttons[2] as HTMLElement);
    expect(await screen.findByRole("heading", { name: "Plan a new trip" })).toBeInTheDocument();
    expect(await screen.findByRole("combobox", { name: "Destination" })).toHaveValue("Chiang Mai");
    expect(screen.getByLabelText("Travelers")).toHaveValue(4);
    expect(screen.getByText("Prices will show in VND and THB")).toBeInTheDocument();
  });

  it("suggestion_card_shows_its_source_links_or_says_there_is_none", async () => {
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const card = within(await screen.findByRole("article", { name: "Đà Lạt" }));
    expect(card.getByRole("link", { name: "Đà Lạt in December" })).toHaveAttribute("href", "https://vnexpress.net/da-lat");
    expect(card.getByRole("link", { name: "dalat.example.com" })).toHaveAttribute("href", "https://dalat.example.com/guide");
    expect(within(screen.getByRole("article", { name: "Chiang Mai" })).getByText("No source for this suggestion yet")).toBeInTheDocument();
  });

  it("suggestions_compare_the_places_then_rank_them_by_need", async () => {
    renderApp(`/chat/${SEED_CONVERSATION_ID}`, { lang: "vi" });
    const title = await screen.findByRole("heading", { name: "So sánh 5 địa điểm" });
    const card = screen.getByRole("article", { name: "Đà Lạt" });
    expect(card).toHaveTextContent("1. Đà Lạt");
    expect(card).toHaveTextContent("Điểm trừ: Crowded and pricier around New Year");
    expect(card).toHaveTextContent(/4 ngày · ~3\.500\.000\s₫\/người \(ước tính\) · Đẹp nhất: tháng 12-3/);
    const table = screen.getByRole("table", { name: "Bảng xếp hạng theo nhu cầu" });
    expect(title.compareDocumentPosition(table) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(within(table).getByRole("row", { name: "Beach and sea views Phú Quốc / Nha Trang" })).toBeInTheDocument();
  });

  it("suggestions_saved_before_the_comparison_still_show_without_empty_lines", async () => {
    const old = {
      name: "Huế",
      country_code: "VN",
      why: "Quiet old capital.",
      length_days: 3,
      est_cost_per_person_vnd: "3000000",
      best_months: [],
      highlights: [],
      source_ids: [],
    };
    addMessage("discover", { kind: "suggestions", cards: [old], rankings: [{ criterion: "Quiet", places: ["Hội An"] }] });
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const card = within(await screen.findByRole("article", { name: "Huế" }));
    expect(card.getByText("Quiet old capital.")).toBeInTheDocument();
    expect(card.queryByText(/Downside|Best:|A good fit/)).not.toBeInTheDocument();
    expect(card.queryByRole("list")).not.toBeInTheDocument();
    // A ranking row that names no listed place is dropped, and the table with it
    expect(screen.queryByText("Hội An")).not.toBeInTheDocument();
  });

  it("suggestion_card_carries_its_length_and_searches_in_the_ui_language", async () => {
    const languages: (string | null)[] = [];
    server.events.on("request:start", ({ request }) => {
      const url = new URL(request.url);
      if (url.pathname.endsWith("/places")) languages.push(url.searchParams.get("language"));
    });
    seeded().request_draft = { start_date: "2027-07-10" };
    const first = renderApp(`/chat/${SEED_CONVERSATION_ID}`, { lang: "vi" });
    await first.user.click(within(await screen.findByRole("article", { name: "Đà Lạt" })).getByRole("button"));
    expect(await screen.findByLabelText("Ngày về")).toHaveValue("2027-07-13");
    expect(screen.queryByText("Gợi ý: 4 ngày")).not.toBeInTheDocument();
    expect(languages[0]).toBe("vi");
    server.events.removeAllListeners();
    first.unmount();

    seeded().request_draft = {};
    const second = renderApp(`/chat/${SEED_CONVERSATION_ID}`, { lang: "vi" });
    await second.user.click(within(await screen.findByRole("article", { name: "Đà Lạt" })).getByRole("button"));
    expect(await screen.findByText("Gợi ý: 4 ngày")).toBeInTheDocument();
    expect(screen.getByLabelText("Ngày về")).toHaveValue("");
  });

  it("booking_cards_have_no_use_button_without_a_trip", async () => {
    addMessage("booking_search", { kind: "hotel", status: "results", query: "", dates: null, cards: HOTEL_CARDS });
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByRole("heading", { name: "Mercure Hai Phong" });
    expect(screen.queryByRole("button", { name: "Use for this trip" })).not.toBeInTheDocument();
  });

  it("use_for_this_trip_fills_the_composer_and_sends_nothing", async () => {
    const { user } = renderApp(`/trips/${DOMESTIC_TRIP_ID}`, { lang: "vi" });
    await user.click(await screen.findByRole("button", { name: "Hỏi về kế hoạch này" }));
    const box = screen.getByRole("textbox", { name: "Tin nhắn" });
    const watch = watchChatBodies();
    await user.type(box, "khách sạn ở Hải Phòng{Enter}");
    await screen.findByRole("heading", { name: "Mercure Hai Phong" });
    await waitFor(() => expect(screen.getByRole("log")).toHaveAttribute("aria-busy", "false"));
    const use = (name: string) =>
      user.click(within(screen.getByRole("heading", { name }).closest("article") as HTMLElement).getByRole("button", { name: "Dùng cho chuyến này" }));
    await use("Mercure Hai Phong");
    expect(box).toHaveValue("Đổi khách sạn thành Mercure Hai Phong, giá 1.450.000 VND một đêm");
    expect(box).toHaveFocus();
    await use("The Light Hotel");
    expect(box).toHaveValue("Đổi khách sạn thành The Light Hotel");
    await user.clear(box);
    await user.type(box, "vé máy bay{Enter}");
    await screen.findByRole("heading", { name: "Vietnam Airlines" });
    await waitFor(() => expect(screen.getByRole("log")).toHaveAttribute("aria-busy", "false"));
    await use("Vietnam Airlines");
    expect(box).toHaveValue("Đổi chiều đi sang máy bay của Vietnam Airlines, giá 1.290.000 VND một người");
    expect(watch.bodies).toHaveLength(2);
    expect(mockDb.trips.find((trip) => trip.id === DOMESTIC_TRIP_ID)?.plan_revision).toBe(1);
    watch.stop();
  });

  it("suggestion_card_without_a_place_match_asks_to_pick_from_search", async () => {
    server.use(http.get(apiUrl("/places"), () => HttpResponse.json({ success: true, data: [], error: null, meta: null })));
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const buttons = await screen.findAllByRole("button", { name: "Plan this trip" });
    await user.click(buttons[0] as HTMLElement);
    expect(await screen.findByText("Pick the destination from the search.")).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "Destination" })).toHaveValue("");
  });

  it("edit_reply_invalidates_trip_and_shows_plan_updated", async () => {
    const { user } = renderApp(`/trips/${DOMESTIC_TRIP_ID}?tab=transport`);
    await screen.findByRole("heading", { level: 1, name: /Đà Lạt in 4 days/ });
    await openTripChat(user);
    await user.type(composer(), "Switch to the flight{Enter}");
    // The streamed line is swapped for the saved message's, so wait for the one that stays
    await waitFor(() => expect(screen.getByText("Plan updated")).toBeInTheDocument());
    await waitFor(() => {
      const outbound = screen.getByRole("region", { name: /^Getting there/ });
      expect(within(outbound).getByText("Vietjet SGN to DLI")).toBeInTheDocument();
    });
  });

  it("edit_reply_in_the_trip_chat_gets_the_action_bar_without_a_reload", async () => {
    const { user } = renderApp(`/trips/${DOMESTIC_TRIP_ID}?tab=transport`);
    await screen.findByRole("heading", { level: 1, name: /Đà Lạt in 4 days/ });
    await openTripChat(user);
    await user.type(composer(), "Switch to the flight{Enter}");
    await waitFor(() => expect(screen.getByText("Plan updated")).toBeInTheDocument());
    expect(await screen.findAllByRole("toolbar", { name: "Message actions" })).toHaveLength(1);
  });

  it("replan_reply_in_the_trip_chat_gets_the_action_bar_without_a_reload", async () => {
    const { user } = renderApp(`/trips/${DOMESTIC_TRIP_ID}`);
    await screen.findByRole("heading", { level: 1, name: /Đà Lạt in 4 days/ });
    await openTripChat(user);
    await user.type(composer(), "Make it 4 people{Enter}");
    await screen.findByText(/Re-planning started/);
    expect(await screen.findAllByRole("toolbar", { name: "Message actions" })).toHaveLength(1);
  });

  it("edit_reply_in_a_chat_opened_from_history_gets_the_action_bar", async () => {
    const { user } = renderApp(`/trips/${DOMESTIC_TRIP_ID}?tab=transport`);
    await screen.findByRole("heading", { level: 1, name: /Đà Lạt in 4 days/ });
    await openTripChat(user);
    await user.click(screen.getByRole("button", { name: "Chat history" }));
    await user.click(await screen.findByRole("button", { name: /^Where should we go in December\?/ }));
    await screen.findAllByRole("button", { name: "Plan this trip" });
    const before = screen.queryAllByRole("toolbar", { name: "Message actions" }).length;
    await user.type(composer(), "Switch to the flight{Enter}");
    await waitFor(() => expect(screen.getByText("Plan updated")).toBeInTheDocument());
    await waitFor(() => expect(screen.getAllByRole("toolbar", { name: "Message actions" })).toHaveLength(before + 1));
  });

  it("conflict_409_reloads_trip_shows_notice_and_keeps_draft", async () => {
    const { user } = renderApp(`/trips/${DOMESTIC_TRIP_ID}`);
    await screen.findByRole("heading", { level: 1, name: /Đà Lạt in 4 days/ });
    await openTripChat(user);
    mockDb.bumpRevision(DOMESTIC_TRIP_ID);
    let tripReads = 0;
    server.events.on("request:start", ({ request }) => {
      if (request.method === "GET" && request.url.endsWith(`/trips/${DOMESTIC_TRIP_ID}`)) tripReads += 1;
    });
    await user.type(composer(), "Switch to the train{Enter}");
    expect(await screen.findByText(/this plan changed/i)).toBeInTheDocument();
    expect(composer()).toHaveValue("Switch to the train");
    expect(tripReads).toBeGreaterThanOrEqual(1);
    server.events.removeAllListeners();
  });

  it("quota_exhausted_disables_composer_with_try_again_tomorrow", async () => {
    mockDb.setQuotaBlockedUntil(new Date(Date.now() + 3_600_000).toISOString());
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    await user.type(composer(), "Where else?{Enter}");
    expect(await screen.findByRole("alert")).toHaveTextContent("We've hit today's free AI limit. Please try again tomorrow.");
    expect(composer()).toBeDisabled();
  });

  it("unmount_mid_stream_aborts_the_request", async () => {
    mockDb.tokenGapMs = 50;
    let aborted = false;
    server.events.on("request:start", ({ request }) => {
      if (new URL(request.url).pathname.endsWith("/chat")) request.signal.addEventListener("abort", () => (aborted = true));
    });
    const { user, unmount } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    await user.type(composer(), "Any tips?{Enter}");
    await screen.findByText(/^Good/);
    const saved = mockDb.messages.length;
    unmount();
    await waitFor(() => expect(aborted).toBe(true));
    await new Promise((resolve) => setTimeout(resolve, 600));
    expect(mockDb.messages.length).toBe(saved);
    server.events.removeAllListeners();
  });

  it("asking_to_plan_shows_prefilled_form_in_chat", async () => {
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await askToPlan(user);
    expect(screen.getByRole("combobox", { name: "Destination" })).toHaveValue("Hải Phòng");
    expect(screen.getByLabelText("Starting from")).toHaveValue("Hà Nội");
    expect(screen.getByText(/I filled in this form from our chat/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create plan" })).toBeInTheDocument();
    expect(screen.queryByText(/"destination"/)).not.toBeInTheDocument();
    expect(mockDb.messages.at(-1)).toMatchObject({ role: "assistant", intent: "create_trip", metadata: { status: "open" } });
  });

  it("form_in_chat_has_no_get_ideas_button", async () => {
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await askToPlan(user);
    expect(screen.queryByRole("button", { name: /Get ideas/ })).not.toBeInTheDocument();
  });

  it("form_cancel_shows_canceled_card_with_trip_facts_after_reload", async () => {
    const { user, unmount } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await askToPlan(user);
    await user.click(screen.getByRole("button", { name: "Cancel" }));
    expect(await screen.findByText("Trip form canceled")).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Destination" })).not.toBeInTheDocument();
    expect(mockDb.messages.at(-1)?.metadata).toMatchObject({ status: "canceled" });

    unmount();
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const card = (await screen.findByText("Trip form canceled")).closest("section");
    expect(card).not.toBeNull();
    const inCard = within(card as HTMLElement);
    expect(inCard.getByRole("heading", { name: "Hải Phòng" })).toBeInTheDocument();
    expect(inCard.getByText("From Hà Nội to Hải Phòng")).toBeInTheDocument();
    expect(inCard.getByText("4 travelers")).toBeInTheDocument();
    expect(inCard.getByText(/3,000,000 per person$/)).toBeInTheDocument();
  });

  it("canceled_form_without_destination_shows_new_trip_title", async () => {
    addMessage("create_trip", { status: "canceled", draft: { travelers: 1 }, trip_id: null });
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const card = (await screen.findByText("Trip form canceled")).closest("section");
    expect(within(card as HTMLElement).getByRole("heading", { name: "New trip" })).toBeInTheDocument();
    expect(within(card as HTMLElement).queryByText(/^From /)).not.toBeInTheDocument();
  });

  it("form_create_shows_progress_then_open_trip_link", async () => {
    const { user, queryClient } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await askToPlan(user);
    await user.click(screen.getByRole("button", { name: "Create plan" }));
    expect(await screen.findByRole("heading", { name: "Making your plan" })).toBeInTheDocument();
    expect(screen.queryByRole("combobox", { name: "Destination" })).not.toBeInTheDocument();
    const created = mockDb.trips.at(-1);
    expect(mockDb.messages.at(-1)).toMatchObject({ intent: "create_trip", metadata: { status: "created", trip_id: created?.id } });

    // Jump the mock clock past the job, then reload the trip instead of waiting for the poll
    mockDb.now = () => new Date(Date.now() + 60_000);
    await queryClient.invalidateQueries({ queryKey: ["trips"] });
    const link = await screen.findByRole("link", { name: "Open trip" });
    expect(link).toHaveAttribute("href", `/trips/${created?.id}`);
    const card = within(link.closest("section") as HTMLElement);
    expect(card.getByRole("heading", { name: "Hải Phòng" })).toBeInTheDocument();
    expect(card.getByText("From Hà Nội to Hải Phòng")).toBeInTheDocument();
    expect(card.getByText("4 travelers")).toBeInTheDocument();
    expect(card.getByText(/3,000,000 per person$/)).toBeInTheDocument();
    expect(card.getByText("Ready")).toBeInTheDocument();
  });

  it("created_form_for_deleted_trip_says_deleted", async () => {
    addMessage("create_trip", { status: "created", draft: {}, trip_id: DOMESTIC_TRIP_ID });
    mockDb.trips = mockDb.trips.filter((trip) => trip.id !== DOMESTIC_TRIP_ID);
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByText("This trip was deleted")).toBeInTheDocument();
  });

  it("hotel_question_shows_slider_with_source_links_after_reload", async () => {
    const { user, unmount } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    await user.type(composer(), "How much is a 4-star hotel in Hai Phong?{Enter}");
    await screen.findByRole("heading", { name: "Mercure Hai Phong" });
    await replySaved();

    const card = within((await screen.findByRole("heading", { name: "Mercure Hai Phong" })).closest("article") as HTMLElement);
    expect(card.getByText("4-star")).toBeInTheDocument();
    expect(card.getByText(/1,450,000/)).toBeInTheDocument();
    expect(card.getByText("Guide price, see the site for the current one")).toBeInTheDocument();
    const link = card.getByRole("link", { name: "Source: booking.com" });
    expect(link).toHaveAttribute("href", "https://www.booking.com/hotel/vn/mercure-hai-phong.html");
    expect(link).toHaveAttribute("target", "_blank");
    expect(screen.getByRole("region", { name: "Hotels from booking sites" })).toBeInTheDocument();
    expect(mockDb.messages.at(-1)).toMatchObject({ intent: "booking_search", metadata: { kind: "hotel", status: "results" } });

    unmount();
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByRole("heading", { name: "Mercure Hai Phong" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Source: agoda.com" })).toBeInTheDocument();
  });

  it("hotel_card_without_price_says_no_price", async () => {
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    await user.type(composer(), "khách sạn ở Hải Phòng bao nhiêu tiền?{Enter}");
    await screen.findByRole("heading", { name: "The Light Hotel" });
    await replySaved();
    const card = within((await screen.findByRole("heading", { name: "The Light Hotel" })).closest("article") as HTMLElement);
    expect(card.getByText("No price shown")).toBeInTheDocument();
  });

  it("hotel_results_link_to_the_live_price_on_booking_sites", async () => {
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    await user.type(composer(), "khách sạn ở Hải Phòng bao nhiêu tiền?{Enter}");
    const card = within((await screen.findByRole("heading", { name: "Mercure Hai Phong" })).closest("article") as HTMLElement);
    expect(card.getByRole("link", { name: "Price on Booking.com" })).toHaveAttribute("href", expect.stringContaining("checkin=2026-12-20"));
    expect(screen.getByText("Check the live price for your dates")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "Price on Agoda" })).toHaveLength(2);
  });

  it("old_hotel_message_from_the_migration_shows_the_slider", async () => {
    addMessage("booking_search", { kind: "hotel", status: "results", query: "", dates: null, cards: HOTEL_CARDS }, "Prices change.");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByRole("heading", { name: "Mercure Hai Phong" })).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Hotels from booking sites" })).toBeInTheDocument();
  });

  it("broken_form_metadata_shows_error_line_and_keeps_thread", async () => {
    addMessage("create_trip", null);
    addMessage("create_trip", { status: "canceled", draft: [1], trip_id: null });
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findAllByText("This trip form could not be shown.")).toHaveLength(2);
    expect(screen.getByText(/five places that fit a cool/)).toBeInTheDocument();
  });
  it("questionnaire_shows_the_first_missing_step_and_saves_a_choice", async () => {
    const { user } = renderApp("/chat");
    const card = within(await openQuestionnaire(user));
    expect(card.getByText("Question 1 of 6")).toBeInTheDocument();
    await user.click(card.getByRole("checkbox", { name: "Food" }));
    await user.click(card.getByRole("button", { name: "Next" }));
    expect(await card.findByRole("heading", { name: "How many people are going?" })).toBeInTheDocument();
    await user.click(card.getByRole("button", { name: "2 people" }));
    expect(await card.findByRole("heading", { name: "About how much per person?" })).toBeInTheDocument();
    expect(savedCard()?.metadata).toMatchObject({ status: "open", step: 2, choices: { "1": ["food"], "2": "2" } });
  });

  it("questionnaire_back_shows_the_previous_answer_selected", async () => {
    const { user } = renderApp("/chat");
    const card = within(await openQuestionnaire(user));
    await user.click(card.getByRole("button", { name: "Skip this question" }));
    await user.click(await card.findByRole("button", { name: "3-4 people" }));
    await card.findByRole("heading", { name: "About how much per person?" });
    await user.click(card.getByRole("button", { name: "Back" }));
    expect(card.getByRole("button", { name: "3-4 people" })).toHaveAttribute("aria-pressed", "true");
    expect(card.getByRole("button", { name: "2 people" })).toHaveAttribute("aria-pressed", "false");
  });

  it("questionnaire_suggest_now_sends_the_card_id_and_shows_destination_cards", async () => {
    const { user } = renderApp("/chat");
    const card = within(await openQuestionnaire(user));
    const watch = watchChatBodies();
    const cardId = savedCard()?.id;
    await user.click(card.getByRole("button", { name: "Suggest now" }));
    expect(await screen.findAllByRole("button", { name: "Plan this trip" })).toHaveLength(5);
    expect(watch.bodies.at(-1)).toMatchObject({ discover_message_id: cardId, content: "Suggest destinations for me" });
    expect(mockDb.messages.find((m) => m.id === cardId)?.metadata).toMatchObject({ status: "done" });
    watch.stop();
  });

  it("done_questionnaire_after_reload_shows_the_chosen_labels", async () => {
    addMessage("discover", {
      kind: "questionnaire",
      status: "done",
      step: 3,
      answers: { travelers: 4, budget_amount: "3000000" },
      choices: { "2": "3_4", "3": "saver" },
    });
    renderApp(`/chat/${SEED_CONVERSATION_ID}`, { lang: "vi" });
    const card = within(await screen.findByRole("region", { name: "Vài câu hỏi về chuyến đi" }));
    expect(card.getByText("Tiết kiệm · ~3 triệu/người")).toBeInTheDocument();
    expect(card.getByText("3-4 người")).toBeInTheDocument();
    expect(card.queryByRole("button")).not.toBeInTheDocument();
  });

  it("migrated_ask_message_shows_only_its_text", async () => {
    addMessage("discover", { kind: "questionnaire", status: "done", step: 0, answers: {}, choices: {} }, "Which month suits you?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByText("Which month suits you?")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "A few questions about your trip" })).not.toBeInTheDocument();
  });

  it("answer_on_a_questionnaire_closed_in_another_tab_says_so_and_shows_it_closed", async () => {
    const { user } = renderApp("/chat");
    const card = within(await openQuestionnaire(user));
    const saved = savedCard();
    if (saved?.metadata && "kind" in saved.metadata && saved.metadata.kind === "questionnaire") {
      saved.metadata = { ...saved.metadata, status: "done", choices: { "1": ["food"] } };
    }
    await user.click(card.getByRole("checkbox", { name: "Food" }));
    await user.click(card.getByRole("button", { name: "Next" }));
    expect(await screen.findByText("Your answers")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Suggest now" })).not.toBeInTheDocument();
  });

  it("hotel_example_card_asks_for_the_stay_dates", async () => {
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.click(screen.getByRole("button", { name: /4-star hotel in Hai Phong/ }));
    expect(await screen.findByText("Which dates do you want to stay?")).toBeInTheDocument();
  });

  it("flight_example_asks_for_the_travel_dates", async () => {
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.click(screen.getByRole("button", { name: /flight from Hà Nội to Đà Nẵng/ }));
    expect(await screen.findByLabelText("Depart")).toBeInTheDocument();
  });

  it("plan_example_opens_the_trip_form_in_the_chat", async () => {
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.click(screen.getByRole("button", { name: /3-day trip to Đà Lạt/ }));
    expect(await screen.findByRole("button", { name: "Create plan" })).toBeInTheDocument();
  });

  it("open_ended_example_card_opens_the_questionnaire_at_the_first_question", async () => {
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.click(screen.getByRole("button", { name: /don't know where to go yet/ }));
    expect(await screen.findByText("Question 1 of 6")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "How do you want this trip to feel?" })).toBeInTheDocument();
  });

  it("dates_sent_on_a_card_closed_in_another_tab_say_so_and_show_it_closed", async () => {
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.type(composer(), "How much is a hotel in Hai Phong?{Enter}");
    await screen.findByText("Which dates do you want to stay?");
    const card = mockDb.messages.at(-1);
    if (card?.metadata && "kind" in card.metadata && card.metadata.kind === "hotel") card.metadata = { ...card.metadata, status: "done" };
    const checkIn = addDays(todayInVietnam(), 10);
    await user.type(screen.getByLabelText("Check-in"), checkIn);
    await user.type(screen.getByLabelText("Check-out"), addDays(checkIn, 2));
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("This was already used in another tab. The chat now shows the latest state.");
    expect(await screen.findByText("Dates sent")).toBeInTheDocument();
  });

  it("hotel_question_without_dates_shows_date_inputs_then_hotel_cards", async () => {
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.type(composer(), "How much is a hotel in Hai Phong?{Enter}");
    expect(await screen.findByText("Which dates do you want to stay?")).toBeInTheDocument();
    const checkIn = addDays(todayInVietnam(), 10);
    await user.type(screen.getByLabelText("Check-in"), checkIn);
    await user.type(screen.getByLabelText("Check-out"), addDays(checkIn, 2));
    const watch = watchChatBodies();
    const cardId = mockDb.messages.at(-1)?.id;
    await user.click(screen.getByRole("button", { name: "Search" }));

    await screen.findByRole("region", { name: "Hotels from booking sites" });
    await replySaved();
    expect(screen.getByRole("region", { name: "Hotels from booking sites" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Mercure Hai Phong" })).toBeInTheDocument();
    expect(watch.bodies.at(-1)).toMatchObject({
      booking_message_id: cardId,
      dates: { check_in: checkIn, check_out: addDays(checkIn, 2) },
    });
    expect(await screen.findByText("Searched with these choices")).toBeInTheDocument();
    watch.stop();
  });

  it("booking_dates_with_check_out_before_check_in_shows_an_error_and_sends_nothing", async () => {
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.type(composer(), "khách sạn ở Hải Phòng{Enter}");
    await screen.findByText("Bạn định nhận phòng và trả phòng ngày nào?");
    const checkIn = addDays(todayInVietnam(), 10);
    await user.type(screen.getByLabelText("Check-in"), checkIn);
    await user.type(screen.getByLabelText("Check-out"), addDays(checkIn, -1));
    const watch = watchChatBodies();
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Check-out must be after check-in.");
    expect(watch.bodies).toHaveLength(0);
    expect(mockDb.messages.at(-1)?.metadata).toMatchObject({ status: "need_dates" });
    watch.stop();
  });

  it("flight_cards_show_route_carrier_price_and_source_link", async () => {
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    await user.type(composer(), "Flight tickets from Hanoi to Da Nang{Enter}");
    await screen.findByRole("region", { name: "Tickets from travel sites" });
    await replySaved();
    const slider = within(await screen.findByRole("region", { name: "Tickets from travel sites" }));
    const flight = within(slider.getByRole("heading", { name: "Vietnam Airlines" }).closest("article") as HTMLElement);
    expect(flight.getByText("Hà Nội - Đà Nẵng")).toBeInTheDocument();
    expect(flight.getByText(/1,290,000/)).toBeInTheDocument();
    expect(flight.getByText("Estimate")).toBeInTheDocument();
    expect(flight.getByText("Guide price, see the site for the current one")).toBeInTheDocument();
    expect(flight.getByRole("link", { name: "View on traveloka.com" })).toHaveAttribute("href", "https://www.traveloka.com/vi-vn/flight/han-dad");
    const train = within(slider.getByRole("heading", { name: "Vietnam Railways" }).closest("article") as HTMLElement);
    expect(train.getByText("No price shown")).toBeInTheDocument();
    expect(train.queryByText(/Guide price/)).toBeNull();
    expect(mockDb.messages.at(-1)).toMatchObject({ intent: "booking_search", metadata: { kind: "flight", status: "results" } });
  });

  it("shows_the_stored_model_label_on_the_picker", async () => {
    seeded().chat_model = LIGHTNING.id;
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByRole("button", { name: `Model: ${LIGHTNING.label}` })).toBeInTheDocument();
  });

  it("shows_auto_for_null_or_unknown_model", async () => {
    seeded().chat_model = "gone/model:free";
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByRole("button", { name: "Model: Auto" })).not.toHaveAttribute("aria-disabled");
  });

  it("picking_a_model_patches_the_conversation", async () => {
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await user.click(await screen.findByRole("button", { name: "Model: Auto" }));
    await user.click(screen.getByRole("menuitemradio", { name: LIGHTNING.label }));
    await waitFor(() => expect(seeded().chat_model).toBe(LIGHTNING.id));
    expect(await screen.findByRole("button", { name: `Model: ${LIGHTNING.label}` })).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: `Model: ${LIGHTNING.label}` }));
    expect(screen.getByRole("menuitemradio", { name: LIGHTNING.label })).toHaveAttribute("aria-checked", "true");
    await user.click(screen.getByRole("menuitemradio", { name: "Auto" }));
    await waitFor(() => expect(seeded().chat_model).toBeNull());
  });

  it("a_refused_pick_shows_an_error_and_reloads_the_model_list", async () => {
    server.use(http.patch(apiUrl("/conversations/:conversationId"), () => HttpResponse.json(
      { success: false, data: null, error: { code: "invalid_request", message: "Unknown chat model" }, meta: null },
      { status: 422 },
    )));
    let modelLoads = 0;
    server.events.on("request:start", ({ request }) => {
      if (request.method === "GET" && new URL(request.url).pathname.endsWith("/models")) modelLoads += 1;
    });
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await user.click(await screen.findByRole("button", { name: "Model: Auto" }));
    await user.click(screen.getByRole("menuitemradio", { name: LIGHTNING.label }));
    expect(await screen.findByText("Could not change the model, try again.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Model: Auto" })).toBeInTheDocument();
    await waitFor(() => expect(modelLoads).toBe(2));
    server.events.removeAllListeners();
  });

  it("model_menu_works_from_the_keyboard", async () => {
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const picker = await screen.findByRole("button", { name: "Model: Auto" });
    picker.focus();
    await user.keyboard("{Enter}");
    expect(screen.getByRole("menuitemradio", { name: "Auto" })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitemradio", { name: "Google: Gemma 4 31B (free)" })).toHaveFocus();
    await user.keyboard("{End}");
    expect(screen.getByRole("menuitemradio", { name: LIGHTNING.label })).toHaveFocus();
    await user.keyboard("{ArrowDown}");
    expect(screen.getByRole("menuitemradio", { name: "Auto" })).toHaveFocus();
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    expect(picker).toHaveFocus();
  });

  it("a_pick_before_the_first_message_goes_on_create", async () => {
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.click(await screen.findByRole("button", { name: "Model: Auto" }));
    await user.click(screen.getByRole("menuitemradio", { name: LIGHTNING.label }));
    await user.type(composer(), "Any tips for packing?{Enter}");
    await waitFor(() => expect(mockDb.conversations.at(-1)?.chat_model).toBe(LIGHTNING.id));
  });

  it("picker_stays_disabled_when_the_list_is_empty", async () => {
    server.use(http.get(apiUrl("/models"), () => HttpResponse.json({ success: true, data: { provider: "openai", default_model: null, models: [] } })));
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const picker = await screen.findByRole("button", { name: "Model: Auto (coming soon)" });
    expect(picker).toHaveAttribute("aria-disabled", "true");
    expect(picker).toHaveAttribute("title", "Coming soon");
    await user.click(picker);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("web_answer_turns_citations_into_source_links", async () => {
    addMessage("advice", { searched: true, sources: [VNEXPRESS] }, "Pháo hoa tháng 6 [1].");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const links = await screen.findAllByRole("link", { name: "Source 1: VnExpress" });
    expect(links).toHaveLength(1);
    expect(links[0]).toHaveAttribute("href", VNEXPRESS.url);
    expect(screen.queryByText("Sources:")).not.toBeInTheDocument();
  });

  it("old_searched_answer_without_sources_keeps_brackets_as_text", async () => {
    addMessage("advice", { searched: true }, "Xem [1].");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByText("Xem [1].")).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Source 1/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Sources:")).not.toBeInTheDocument();
  });

  it("copy_puts_answer_and_sources_on_the_clipboard", async () => {
    addMessage("advice", { searched: true, sources: [VNEXPRESS] }, "Pháo hoa tháng 6 [1].");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const write = vi.spyOn(navigator.clipboard, "writeText");
    await user.click(await lastToolbarButton("Copy"));
    expect(write).toHaveBeenCalledWith("Pháo hoa tháng 6 [1].\n\nSources:\n[1] VnExpress – https://vnexpress.net/a");
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("copy_that_fails_keeps_the_copy_button", async () => {
    addMessage("advice", null, "Mang áo khoác.");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    vi.spyOn(navigator.clipboard, "writeText").mockRejectedValue(new Error("denied"));
    const copy = await lastToolbarButton("Copy");
    await user.click(copy);
    await waitFor(() => expect(copy).toHaveAccessibleName("Copy"));
    expect(screen.queryByRole("button", { name: "Copied" })).not.toBeInTheDocument();
  });

  it("sources_button_lists_links_and_falls_back_to_domain", async () => {
    addMessage("advice", { searched: true, sources: [{ n: 1, title: null, url: "https://www.dulich.vn/b" }] }, "Xem [1].");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const sources = await lastToolbarButton("Sources (1)");
    expect(sources).toHaveAttribute("aria-expanded", "false");
    await user.click(sources);
    expect(sources).toHaveAttribute("aria-expanded", "true");
    const list = screen.getByRole("list", { name: "Sources (1)" });
    expect(within(list).getByRole("link", { name: /www\.dulich\.vn/ })).toHaveAttribute("href", "https://www.dulich.vn/b");
  });

  it("answer_without_sources_has_no_sources_button", async () => {
    addMessage("advice", null, "Mang áo khoác.");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const bar = (await screen.findAllByRole("toolbar", { name: "Message actions" })).at(-1) as HTMLElement;
    expect(within(bar).getByRole("button", { name: "Copy" })).toBeInTheDocument();
    expect(within(bar).queryByRole("button", { name: /^Sources/ })).not.toBeInTheDocument();
  });

  it("dislike_opens_a_dialog_and_other_shows_the_note", async () => {
    addMessage("advice", null, "Mang áo khoác.");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const dislike = await lastToolbarButton("Not helpful");
    await user.click(dislike);
    expect(dislike).toHaveAttribute("aria-pressed", "true");
    const dialog = within(screen.getByRole("dialog", { name: "What went wrong?" }));
    const send = dialog.getByRole("button", { name: "Send" });
    expect(send).toBeDisabled();
    expect(dialog.queryByRole("textbox")).not.toBeInTheDocument();
    const wrong = dialog.getByRole("radio", { name: "Wrong information" });
    await user.click(wrong);
    expect(send).toBeEnabled();
    await user.click(dialog.getByRole("radio", { name: "Other" }));
    expect(wrong).not.toBeChecked();
    await user.type(dialog.getByRole("textbox", { name: "Tell us what went wrong" }), "Sai giá");
    await user.click(send);
    expect(await screen.findByText("Thanks for your feedback")).toBeInTheDocument();
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("canceling_the_feedback_dialog_clears_the_dislike", async () => {
    addMessage("advice", null, "Mang áo khoác.");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const dislike = await lastToolbarButton("Not helpful");
    await user.click(dislike);
    await user.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(dislike).toHaveAttribute("aria-pressed", "false");
    expect(screen.queryByText("Thanks for your feedback")).not.toBeInTheDocument();
  });

  it("welcome_panel_shows_the_app_logo", async () => {
    renderApp("/chat");
    const heading = await screen.findByRole("heading", { name: "Where would you like to go?" });
    const welcome = heading.closest("section") as HTMLElement;
    expect(welcome.querySelector("svg")).toHaveAttribute("width", "48");
    expect(welcome.querySelector(".lucide-sparkles")).toBeNull();
  });

  it("streaming_reply_has_no_action_bar", async () => {
    mockDb.tokenGapMs = 200;
    const { user } = renderApp("/chat");
    await screen.findByRole("heading", { name: "Where would you like to go?" });
    await user.type(composer(), "Is December cold in Hà Nội?{Enter}");
    await screen.findByText("Thinking...");
    expect(screen.queryByRole("toolbar", { name: "Message actions" })).not.toBeInTheDocument();
    mockDb.tokenGapMs = 0;
    await waitFor(() => expect(screen.getByRole("log")).toHaveAttribute("aria-busy", "false"), { timeout: 3000 });
    expect(await screen.findAllByRole("toolbar", { name: "Message actions" })).toHaveLength(1);
  });
});

const CITY = "Thành phố Hồ Chí Minh";

// Take the origin out of the seeded conversation's draft
function dropDraftOrigin() {
  const { origin: _, ...rest } = seeded().request_draft ?? {};
  seeded().request_draft = rest;
}

// Wait until the location chip shows the mock city, so the page knows it
const waitForCity = () => screen.findAllByRole("status", { name: "Your location" });

// Open the questionnaire and skip to question 4, the starting point
async function openOriginStep(user: ReturnType<typeof renderApp>["user"]) {
  const card = within(await openQuestionnaire(user));
  for (const heading of ["How many people are going?", "About how much per person?", "Where are you starting from?"]) {
    await user.click(card.getByRole("button", { name: "Skip this question" }));
    await card.findByRole("heading", { name: heading });
  }
  return card;
}

describe("ChatPanel with the visitor's location", () => {
  it("sends_default_origin_when_the_location_is_known", async () => {
    fakeIpLocation("allow");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await waitForCity();
    const watch = watchChatBodies();
    await user.type(composer(), "Is December cold?{Enter}");
    await waitFor(() => expect(watch.bodies.at(-1)).toMatchObject({ default_origin: CITY }));
    watch.stop();
  });

  it("omits_default_origin_when_the_location_is_unknown", async () => {
    fakeIpLocation("deny");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    const watch = watchChatBodies();
    await user.type(composer(), "Is December cold?{Enter}");
    await waitFor(() => expect(watch.bodies).toHaveLength(1));
    expect(watch.bodies[0]).not.toHaveProperty("default_origin");
    watch.stop();
  });

  it("flight_dates_card_prefills_the_draft_origin_over_the_current_city", async () => {
    fakeIpLocation("allow");
    seeded().request_draft = { ...seeded().request_draft, origin: "Cần Thơ" };
    addMessage("booking_search", { kind: "flight", status: "need_dates", query: "flights to Da Nang" }, "When do you want to travel?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await waitForCity();
    expect(await screen.findByLabelText("Starting from")).toHaveValue("Cần Thơ");
  });

  it("flight_dates_card_shows_the_city_once_it_arrives_and_sends_no_untouched_origin", async () => {
    fakeIpLocation("allow", 300);
    dropDraftOrigin();
    addMessage("booking_search", { kind: "flight", status: "need_dates", query: "flights to Da Nang" }, "When do you want to travel?");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const field = await screen.findByLabelText("Starting from");
    expect(field).toHaveValue("Hà Nội");
    await waitForCity();
    expect(field).toHaveValue(CITY);
    await user.type(screen.getByLabelText("Depart"), addDays(todayInVietnam(), 10));
    await user.type(screen.getByLabelText("Return"), addDays(todayInVietnam(), 12));
    const watch = watchChatBodies();
    await user.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(watch.bodies).toHaveLength(1));
    expect(watch.bodies[0]).not.toHaveProperty("origin");
    expect(watch.bodies[0]).toMatchObject({ default_origin: CITY });
    watch.stop();
  });

  it("flight_dates_card_sends_an_origin_the_visitor_typed", async () => {
    addMessage("booking_search", { kind: "flight", status: "need_dates", query: "flights to Da Nang" }, "When do you want to travel?");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const field = await screen.findByLabelText("Starting from");
    await user.clear(field);
    await user.type(field, "Huế");
    await user.type(screen.getByLabelText("Depart"), addDays(todayInVietnam(), 10));
    await user.type(screen.getByLabelText("Return"), addDays(todayInVietnam(), 12));
    const watch = watchChatBodies();
    await user.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(watch.bodies).toHaveLength(1));
    expect(watch.bodies[0]).toMatchObject({ origin: "Huế" });
    watch.stop();
  });

  it("flight_dates_card_without_draft_origin_prefills_the_current_city", async () => {
    fakeIpLocation("allow");
    dropDraftOrigin();
    addMessage("booking_search", { kind: "flight", status: "need_dates", query: "flights to Da Nang" }, "When do you want to travel?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await waitForCity();
    expect(await screen.findByLabelText("Starting from")).toHaveValue(CITY);
  });

  it("flight_dates_card_without_any_origin_prefills_hanoi", async () => {
    dropDraftOrigin();
    addMessage("booking_search", { kind: "flight", status: "need_dates", query: "flights to Da Nang" }, "When do you want to travel?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByLabelText("Starting from")).toHaveValue("Hà Nội");
  });

  it("flight_dates_card_prefers_the_prefill_origin", async () => {
    addMessage("booking_search", { ...FLIGHT_CARD, prefill: { ...FLIGHT_PREFILL, origin: "Cần Thơ" } }, "When?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByLabelText("Starting from")).toHaveValue("Cần Thơ");
  });

  it("flight_card_starts_on_round_trip_and_needs_a_return", async () => {
    addMessage("booking_search", { ...FLIGHT_CARD, prefill: FLIGHT_PREFILL }, "When?");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByRole("switch", { name: "Round trip" })).toHaveAttribute("aria-checked", "true");
    await user.type(screen.getByLabelText("Depart"), addDays(todayInVietnam(), 10));
    const watch = watchChatBodies();
    await user.click(screen.getByRole("button", { name: "Search" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Pick a return date, or switch to one way.");
    expect(watch.bodies).toHaveLength(0);
    watch.stop();
  });

  it("one_way_toggle_clears_the_return_and_sends_null", async () => {
    addMessage("booking_search", { ...FLIGHT_CARD, prefill: FLIGHT_PREFILL }, "When?");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const depart = addDays(todayInVietnam(), 10);
    await user.type(await screen.findByLabelText("Depart"), depart);
    await user.type(screen.getByLabelText("Return"), addDays(depart, 3));
    await user.click(screen.getByRole("switch", { name: "Round trip" }));
    expect(screen.queryByLabelText("Return")).not.toBeInTheDocument();
    const watch = watchChatBodies();
    await user.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(watch.bodies).toHaveLength(1));
    expect(watch.bodies[0]).toMatchObject({ dates: { depart, return: null } });
    watch.stop();
  });

  it("one_way_prefill_starts_with_the_switch_off", async () => {
    addMessage("booking_search", { ...FLIGHT_CARD, prefill: { ...FLIGHT_PREFILL, trip_type: "one_way" } }, "When?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByRole("switch", { name: "Round trip" })).toHaveAttribute("aria-checked", "false");
    expect(screen.queryByLabelText("Return")).not.toBeInTheDocument();
  });

  it("card_prefills_destination_and_depart_from_prefill", async () => {
    const depart = addDays(todayInVietnam(), 10);
    addMessage("booking_search", { ...FLIGHT_CARD, prefill: { ...FLIGHT_PREFILL, dates: { depart, return: null } } }, "When?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByLabelText("Destination")).toHaveValue("Huế");
    expect(screen.getByLabelText("Depart")).toHaveValue(depart);
  });

  it("edited_destination_is_sent", async () => {
    addMessage("booking_search", { ...FLIGHT_CARD, prefill: FLIGHT_PREFILL }, "When?");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const field = await screen.findByLabelText("Destination");
    await user.clear(field);
    await user.type(field, "Đà Nẵng");
    const depart = addDays(todayInVietnam(), 10);
    await user.type(screen.getByLabelText("Depart"), depart);
    await user.type(screen.getByLabelText("Return"), addDays(depart, 2));
    const watch = watchChatBodies();
    await user.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(watch.bodies).toHaveLength(1));
    expect(watch.bodies[0]).toMatchObject({ destination: "Đà Nẵng" });
    expect(watch.bodies[0]).not.toHaveProperty("origin");
    watch.stop();
  });

  it("cleared_destination_is_not_sent", async () => {
    addMessage("booking_search", { ...FLIGHT_CARD, prefill: FLIGHT_PREFILL }, "When?");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await user.clear(await screen.findByLabelText("Destination"));
    const depart = addDays(todayInVietnam(), 10);
    await user.type(screen.getByLabelText("Depart"), depart);
    await user.type(screen.getByLabelText("Return"), addDays(depart, 2));
    const watch = watchChatBodies();
    await user.click(screen.getByRole("button", { name: "Search" }));
    await waitFor(() => expect(watch.bodies).toHaveLength(1));
    expect(watch.bodies[0]).not.toHaveProperty("destination");
    watch.stop();
  });

  it("hotel_card_shows_a_place_to_stay_field_prefilled", async () => {
    addMessage("booking_search", { kind: "hotel", status: "need_dates", query: "hotels", prefill: { destination: "Đà Lạt" } }, "When?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByLabelText("Place to stay")).toHaveValue("Đà Lạt");
    expect(screen.queryByRole("switch")).not.toBeInTheDocument();
  });

  it("flight_summary_shows_route_dates_and_footer_after_search", async () => {
    addMessage("booking_search", { ...FLIGHT_CARD, prefill: FLIGHT_PREFILL }, "When?");
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const depart = addDays(todayInVietnam(), 10);
    await user.type(await screen.findByLabelText("Depart"), depart);
    await user.type(screen.getByLabelText("Return"), addDays(depart, 3));
    await user.click(screen.getByRole("button", { name: "Search" }));
    const summary = within(await screen.findByRole("region", { name: "Huế" }));
    expect(summary.getByText("From Hà Nội to Huế")).toBeInTheDocument();
    expect(summary.getByText(formatDateRange(depart, addDays(depart, 3), "en").replace(/\s+/g, " "))).toBeInTheDocument();
    expect(summary.getByText("Searched with these choices")).toBeInTheDocument();
  });

  it("one_way_summary_says_one_way", async () => {
    const depart = addDays(todayInVietnam(), 10);
    const chosen = { dates: { depart, return: null }, origin: "Hà Nội", destination: "Huế" };
    addMessage("booking_search", { ...FLIGHT_CARD, status: "done", prefill: FLIGHT_PREFILL, chosen }, "When?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const summary = within(await screen.findByRole("region", { name: "Huế" }));
    expect(summary.getByText(`${formatDay(depart, "en")} · One way`)).toBeInTheDocument();
  });

  it("hotel_summary_shows_place_dates_and_nights", async () => {
    const checkIn = addDays(todayInVietnam(), 10);
    const chosen = { dates: { check_in: checkIn, check_out: addDays(checkIn, 3) }, destination: "Đà Lạt" };
    addMessage("booking_search", { kind: "hotel", status: "done", query: "hotels", prefill: { destination: "Đà Lạt" }, chosen }, "When?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    const summary = within(await screen.findByRole("region", { name: "Đà Lạt" }));
    expect(summary.getByText(`${formatDateRange(checkIn, addDays(checkIn, 3), "en")} · 3 nights`.replace(/\s+/g, " "))).toBeInTheDocument();
  });

  it("summary_without_destination_uses_the_kind_as_title", async () => {
    const depart = addDays(todayInVietnam(), 10);
    const chosen = { dates: { depart, return: null }, origin: "Hà Nội", destination: null };
    addMessage("booking_search", { ...FLIGHT_CARD, status: "done", chosen }, "When?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByRole("region", { name: "Flight tickets" })).toBeInTheDocument();
  });

  it("legacy_done_card_shows_the_one_line", async () => {
    addMessage("booking_search", { ...FLIGHT_CARD, status: "done" }, "When?");
    renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    expect(await screen.findByText("Dates sent")).toBeInTheDocument();
    expect(screen.queryByText("Searched with these choices")).not.toBeInTheDocument();
  });

  it("new_trip_form_opened_before_the_location_shows_the_city_when_it_arrives", async () => {
    fakeIpLocation("allow", 300);
    const { user } = renderApp("/");
    await user.click(await screen.findByRole("button", { name: "New trip" }));
    const field = within(await screen.findByRole("dialog", { name: "Plan a new trip" })).getByLabelText("Starting from");
    expect(field).toHaveValue("Hà Nội");
    await waitFor(() => expect(field).toHaveValue(CITY));
  });

  it("new_trip_form_keeps_an_origin_the_visitor_typed_when_the_city_arrives", async () => {
    fakeIpLocation("allow", 300);
    const { user } = renderApp("/");
    await user.click(await screen.findByRole("button", { name: "New trip" }));
    const field = within(await screen.findByRole("dialog", { name: "Plan a new trip" })).getByLabelText("Starting from");
    await user.clear(field);
    await user.type(field, "Huế");
    await waitForCity();
    expect(field).toHaveValue("Huế");
  });

  it("get_ideas_from_the_new_trip_form_leaves_an_untouched_origin_out_of_the_draft", async () => {
    fakeIpLocation("allow");
    const created: Record<string, unknown>[] = [];
    server.events.on("request:start", ({ request }) => {
      if (request.method === "POST" && new URL(request.url).pathname.endsWith("/conversations")) {
        void request.clone().json().then((body) => created.push(body as Record<string, unknown>));
      }
    });
    const { user } = renderApp("/");
    await waitForCity();
    await user.click(screen.getByRole("button", { name: "New trip" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Plan a new trip" }));
    await user.click(dialog.getByRole("button", { name: /Get ideas/ }));
    await waitFor(() => expect(created).toHaveLength(1));
    expect(created[0]?.draft).not.toHaveProperty("origin");
    server.events.removeAllListeners();
  });

  it("asks_for_the_location_once_even_after_a_failure", async () => {
    fakeIpLocation("allow");
    let calls = 0;
    server.use(
      http.get(apiUrl("/weather/current"), () => {
        calls += 1;
        return HttpResponse.json({ success: false, error: { code: "unavailable", message: "x" } }, { status: 503 });
      }),
    );
    const { user } = renderApp(`/chat/${SEED_CONVERSATION_ID}`);
    await screen.findByText(/five places that fit a cool/);
    await user.click(screen.getAllByRole("link", { name: "My trips" })[0] as HTMLElement);
    await user.click(await screen.findByRole("button", { name: "New trip" }));
    await screen.findByRole("dialog", { name: "Plan a new trip" });
    expect(calls).toBe(1);
  });

  it("new_trip_form_prefills_the_current_city", async () => {
    fakeIpLocation("allow");
    const { user } = renderApp("/");
    await waitForCity();
    await user.click(screen.getByRole("button", { name: "New trip" }));
    const dialog = within(await screen.findByRole("dialog", { name: "Plan a new trip" }));
    expect(dialog.getByLabelText("Starting from")).toHaveValue(CITY);
  });

  it("questionnaire_origin_step_shows_the_current_city_first_and_selected", async () => {
    fakeIpLocation("allow");
    const { user } = renderApp("/chat");
    await waitForCity();
    const card = await openOriginStep(user);
    const [first] = card.getAllByRole("button", { pressed: true });
    expect(first).toHaveAccessibleName(`${CITY} (where you are)`);
    expect(card.getByRole("button", { name: "Hà Nội" })).toHaveAttribute("aria-pressed", "false");
    await user.click(card.getByRole("button", { name: `${CITY} (where you are)` }));
    await card.findByRole("heading", { name: "When do you want to go?" });
    expect(savedCard()?.metadata).toMatchObject({ answers: { origin: CITY } });
  });

  it("questionnaire_origin_step_selects_hanoi_when_the_location_is_unknown", async () => {
    const { user } = renderApp("/chat");
    const card = await openOriginStep(user);
    expect(card.queryByRole("button", { name: /where you are/ })).not.toBeInTheDocument();
    expect(card.getByRole("button", { name: "Hà Nội" })).toHaveAttribute("aria-pressed", "true");
  });
});

// A button of the newest message's action bar
async function lastToolbarButton(name: string) {
  const bar = (await screen.findAllByRole("toolbar", { name: "Message actions" })).at(-1) as HTMLElement;
  return within(bar).getByRole("button", { name });
}
