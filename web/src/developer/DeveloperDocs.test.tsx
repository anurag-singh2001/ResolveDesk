import { fireEvent, screen } from "@testing-library/react";
import { useLayoutEffect } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { summarizeGit } from "../../developerActivity";
import { mockFetch, renderApp } from "../test/utils";
import DeveloperDocs from "./DeveloperDocs";
import { guides, progress, readSprints, searchGuides, tracker } from "./handbook";

describe("local developer handbook", () => {
  it("opens without a tenant session and searches by section", async () => {
    const { calls } = mockFetch({});
    renderApp("/docs");
    expect(await screen.findByRole("heading", { name: "Developer handbook" })).toBeVisible();
    const search = screen.getByRole("searchbox");
    fireEvent.keyDown(window, { key: "/" });
    expect(search).toHaveFocus();
    fireEvent.change(search, { target: { value: "query_embed" } });
    const result = screen.getByRole("link", { name: /Embeddings and storage/ });
    expect(result).toHaveAttribute("href", "/docs/rag#embeddings-and-storage");
    fireEvent.click(result);
    expect(await screen.findByRole("heading", { name: "RAG & PDF indexing" })).toBeVisible();
    expect(document.querySelector("#embeddings-and-storage")).toBeTruthy();
    expect(calls).toEqual([]);
  });

  it("hears the search shortcut as soon as the page is there", () => {
    // No act(): it would also run the late effects that a real first paint leaves for later.
    const box = document.body.appendChild(document.createElement("div"));
    const root = createRoot(box);
    const inAct = (globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean });
    const was = inAct.IS_REACT_ACT_ENVIRONMENT;
    inAct.IS_REACT_ACT_ENVIRONMENT = false;
    const seen: boolean[] = [];
    const watch = vi.spyOn(window, "addEventListener");
    function Shown() {
      // The last layout effect of the first commit: what a reader can already press.
      useLayoutEffect(() => { seen.push(watch.mock.calls.some(([type]) => type === "keydown")); });
      return null;
    }
    try {
      flushSync(() => root.render(<MemoryRouter initialEntries={["/docs"]}><DeveloperDocs /><Shown /></MemoryRouter>));
      expect(seen[0]).toBe(true);
    } finally {
      root.unmount();
      box.remove();
      inAct.IS_REACT_ACT_ENVIRONMENT = was;
    }
  });

  it("has unique targets and searches generated API paths and schema sections", () => {
    for (const page of guides) {
      const ids = page.sections.map(s => s.anchor);
      expect(new Set(ids).size).toBe(ids.length);
    }
    expect(searchGuides("/policies/uploads").some(r => r.path === "/docs/api#policies")).toBe(true);
    expect(searchGuides("policy_chunks")[0].path).toBe("/docs/schema#policy_chunks");
  });

  it("reads the sprint table, story suffixes and partial status", () => {
    const data = readSprints("| 19 | Active from today | Test |\r\n- [~] S19.1a Build (3 SP, dev)\r\n- [x] S19.1b Check (2 SP)");
    expect(data.active).toBe(19);
    expect(data.stories.map(s => [s.id, s.status, s.points])).toEqual([
      ["S19.1a", "In progress", 3], ["S19.1b", "Verified", 2],
    ]);
    expect(readSprints("- [ ] S20.1 Test (1 SP)").active).toBeUndefined();
    expect(readSprints("- [ ] S20.1 Test (1 SP)").stories[0].status).toBe("Open");
    expect(tracker.history.filter(s => /^Active\b/i.test(s.dates)).length).toBeLessThanOrEqual(1);
    expect(new Set(tracker.stories.map(s => s.id)).size).toBe(tracker.stories.length);
    if (tracker.active) {
      const { total } = progress(tracker.active);
      const dates = tracker.history.find(s => s.number === tracker.active)!.dates;
      expect(dates).toContain(total + " SP");
      expect(total).toBeGreaterThan(0);
    }
  });

  it("keeps the last verified sprint visible until the next sprint starts", () => {
    const closed = readSprints("| 18 | Closed | Done |\n- [x] S18.1 Done (3 SP, dev)\n- [ ] S19.1 Later (1 SP, dev)");
    expect(closed.active).toBeUndefined();
    expect(closed.current).toBe(18);
  });

  it("selects a newly planned sprint even when every story is open", () => {
    const planned = readSprints([
      "| 16 | Closed | Verified |",
      "| 17 | Active from today · 8 SP | Planning |",
      "- [x] S16.4 Recovery (3 SP, builder)",
      "- [ ] S17.1c Evidence (5 SP, builder)",
      "- [ ] S17.1d Access (3 SP, builder)",
    ].join("\n"));
    expect(planned.current).toBe(17);
    expect(planned.stories.filter(s => s.sprint === planned.current).map(s => s.status))
      .toEqual(["Open", "Open"]);
  });

  it("renders the live checklist and credits completed points", async () => {
    renderApp("/docs/progress");
    const selector = await screen.findByLabelText("Sprint");
    const n = tracker.stories[0].sprint;
    fireEvent.change(selector, { target: { value: String(n) } });
    const { stories, total } = progress(n);
    const bar = screen.getByRole("progressbar");
    expect(bar).toHaveAttribute("max", String(total));
    expect(bar).toHaveAttribute("value", String(stories.filter(s => s.status === "Verified").reduce((sum, s) => sum + s.points, 0)));
  });

  it("keeps the written log available without git", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 503 })));
    renderApp("/docs/log");
    fireEvent.click(await screen.findByText("Recent Git activity"));
    expect(await screen.findByText(/Local Git history unavailable/)).toBeVisible();
    expect(screen.getByRole("heading", { name: /2026-12-19 · Developer handbook/ })).toBeVisible();
  });

  it("navigates to a past sprint when searching for a specific story", async () => {
    const story = tracker.stories[0];
    renderApp("/docs");
    fireEvent.change(await screen.findByRole("searchbox"), { target: { value: story.id + " " + story.title } });
    fireEvent.click(screen.getByRole("link", { name: new RegExp("^" + story.id + " ") }));
    expect(await screen.findByLabelText("Sprint")).toHaveValue(String(story.sprint));
    expect(document.getElementById(story.id)).toHaveClass("doc-selected");
  });

  it("maps only dates, hashes and fixed area names from Git", () => {
    const sha = "a".repeat(40);
    expect(summarizeGit("\x00" + sha + " 2026-12-12\napp/rag/private.pdf\nweb/path\nweb/extra\nsecret.txt\n\x00bad"))
      .toEqual([{ sha, date: "2026-12-12", areas: ["Project", "Retrieval", "Web"] }]);
  });
});
