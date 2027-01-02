import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterAll, afterEach, beforeAll, beforeEach } from "vitest";
import { mockDb } from "../mocks/mockDb.ts";
import { server } from "../mocks/server.ts";

// A streamed reply renders once per token; with every test file running in parallel (and on CI
// runners) that can pass the default 1 s, so findBy/waitFor wait up to 3 s
configure({ asyncUtilTimeout: 3000 });

beforeAll(() => server.listen({ onUnhandledFrame: "error" }));
beforeEach(() => {
  mockDb.reset();
  mockDb.tokenGapMs = 0;
  localStorage.clear();
  document.documentElement.className = "";
});
afterEach(() => {
  cleanup();
  server.resetHandlers();
});
afterAll(() => server.close());

// jsdom has no modal dialog support; give it the open/close behaviour the app relies on
if (!HTMLDialogElement.prototype.showModal) {
  HTMLDialogElement.prototype.showModal = function showModal(this: HTMLDialogElement) {
    this.setAttribute("open", "");
  };
  HTMLDialogElement.prototype.close = function close(this: HTMLDialogElement) {
    if (!this.hasAttribute("open")) return;
    this.removeAttribute("open");
    this.dispatchEvent(new Event("close"));
  };
}

// jsdom has no layout, so it never reports a size; the graph library only needs the class to exist
globalThis.ResizeObserver ??= class {
  observe() {}
  unobserve() {}
  disconnect() {}
};
