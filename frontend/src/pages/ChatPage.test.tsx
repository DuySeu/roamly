import { screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { mockDb } from "../mocks/mockDb.ts";
import { fakeIpLocation } from "../test/ipLocation.ts";
import { renderApp } from "../test/renderApp.tsx";

const composer = () => screen.getByRole("textbox", { name: "Message" });

describe("ChatPage", () => {
  it("location_chip_sits_in_the_page_header_not_the_sidebar", async () => {
    fakeIpLocation("allow");
    renderApp("/chat");
    const header = screen.getByRole("heading", { level: 1 }).closest("header") as HTMLElement;
    expect(await within(header).findByRole("status", { name: "Your location" })).toHaveTextContent("Thành phố Hồ Chí Minh");
    expect(within(screen.getByRole("complementary")).queryByRole("status")).not.toBeInTheDocument();
  });

  it("chat_route_without_id_shows_the_discovery_prompt", () => {
    renderApp("/chat");
    expect(screen.getByRole("heading", { level: 1, name: "Get ideas" })).toBeInTheDocument();
    expect(screen.getByText("Let's come up with ideas for your trip")).toBeInTheDocument();
  });

  it("chat_route_without_id_creates_conversation_on_first_send_and_updates_url", async () => {
    const { user } = renderApp("/chat");
    await user.type(composer(), "Where should 4 friends go in December?{Enter}");
    await waitFor(() => expect(mockDb.conversations).toHaveLength(2));
    // The page now shows the saved conversation, which only happens at /chat/<id>
    expect(await screen.findByRole("heading", { level: 1, name: "Where should 4 friends go in December?" })).toBeInTheDocument();
    expect(screen.getAllByText("Where should 4 friends go in December?", { selector: "li" })).toHaveLength(1);
  });

  it("discovery_suggest_now_on_the_questionnaire_shows_the_numbered_comparison", async () => {
    const { user } = renderApp("/chat");
    await user.type(composer(), "Give me ideas for December{Enter}");
    await user.click(await screen.findByRole("button", { name: "Suggest now" }));
    expect(await screen.findAllByRole("button", { name: "Plan this trip" })).toHaveLength(5);
    expect(screen.getByRole("heading", { name: "Chiang Mai" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Compare 5 places" })).toBeInTheDocument();
    expect(screen.getAllByText(/\/person \(estimate\)/)).toHaveLength(5);
  });

  it("has_no_new_chat_button", async () => {
    renderApp(`/chat/${mockDb.conversations[0]?.id}`);
    await screen.findByText(/five places that fit a cool/);
    expect(screen.queryByRole("button", { name: "New chat" })).toBeNull();
  });

  it("get_ideas_link_empties_the_thread", async () => {
    const { user } = renderApp(`/chat/${mockDb.conversations[0]?.id}`);
    await screen.findByText(/five places that fit a cool/);
    await user.click(screen.getByRole("link", { name: "Get ideas" }));
    expect(screen.getByText("Let's come up with ideas for your trip")).toBeInTheDocument();
    expect(screen.queryByText(/five places that fit a cool/)).toBeNull();
  });
});
