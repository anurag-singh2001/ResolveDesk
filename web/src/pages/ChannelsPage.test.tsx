import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Channel, ChannelStatus, ChannelsResponse, Role } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";
import { statusText } from "./ChannelsPage";

// Made-up systems only: the real catalogue lives in the vertical packs.
function channel(over: Partial<Channel> = {}): Channel {
  return {
    key: "alpha_app",
    name: "Alpha App",
    kind: "delivery_app",
    status: "needs_approval",
    reads: ["Orders placed in Alpha App"],
    can_do: ["Link a complaint to the right order"],
    cannot_do: ["Refund an Alpha App order"],
    business_provides: ["Your Alpha partner ID"],
    platform_approval: true,
    partner_app_note: "Refunds and complaints for orders placed in this app stay in the partner app.",
    last_received_at: null,
    requested_at: null,
    ...over,
  };
}

const lists = (tag: string) => ({ reads: [`Reads ${tag}`], can_do: [`Does ${tag}`], cannot_do: [`Cannot ${tag}`], business_provides: [`Provide ${tag}`] });
const own = channel({ key: "own_till", name: "Own Till", kind: "pos", status: "demo_data", platform_approval: false, partner_app_note: null, ...lists("till") });
const chat = channel({ key: "chat_x", name: "Chat X", kind: "messaging", status: "available_on_request", platform_approval: false, partner_app_note: null, ...lists("chat") });

function res(channels: Channel[], demo = true): ChannelsResponse {
  return { demo, channels };
}

function open(role: Role, body: ChannelsResponse, extra: Record<string, unknown> = {}) {
  seedSession();
  const mock = mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /approvals": { body: [] },
    "GET /channels": { body },
    ...extra,
  });
  const view = renderApp("/channels");
  return { ...mock, view };
}

describe("channels page", () => {
  it("shows each card with its plain-words status and the partner-app note on delivery apps", async () => {
    open("hq_owner", res([channel(), own, chat]));
    expect(await screen.findByRole("heading", { name: "Alpha App" })).toBeInTheDocument();
    expect(screen.getByText("Needs approval")).toBeInTheDocument();
    expect(screen.getByText("Demo data")).toBeInTheDocument();
    expect(screen.getByText("Available on request")).toBeInTheDocument();
    const notes = screen.getAllByTestId("partner-app-note");
    expect(notes).toHaveLength(1);
    expect(notes[0]).toHaveTextContent("stay in the partner app");
    expect(screen.getByText("Refund an Alpha App order")).toBeInTheDocument();
    expect(screen.getByText("Your Alpha partner ID")).toBeInTheDocument();
    expect(screen.getByText(/Demo data: no system is connected/)).toBeInTheDocument();
  });

  it("never shows a Connected badge on demo data", async () => {
    open("hq_owner", res([channel({ status: "connected", last_received_at: "2026-12-24T10:00:00Z" })], true));
    expect(await screen.findByRole("heading", { name: "Alpha App" })).toBeInTheDocument();
    expect(screen.queryByText("Connected")).toBeNull();
    expect(screen.queryByText(/Last update/)).toBeNull();
    expect(statusText("connected", true)).toBe("Demo data");
  });

  it("names a connected system and its last update only outside demo", async () => {
    open("hq_owner", res([channel({ status: "connected", last_received_at: "2026-12-24T10:00:00Z" })], false));
    expect(await screen.findByText("Connected")).toBeInTheDocument();
    expect(screen.getByText(/Last update/)).toBeInTheDocument();
  });

  it("shows a simulated card as Simulated, not a live connection, and never Connected", async () => {
    for (const demo of [true, false]) {
      const { view } = open("hq_owner", res([channel({ status: "simulated", last_received_at: "2026-12-26T10:00:00Z" }), own], demo));
      expect(await screen.findByText("Simulated")).toBeInTheDocument();
      expect(screen.getByTestId("simulated-note")).toHaveTextContent("Receiving simulated events from a test endpoint. Not a live connection.");
      expect(screen.queryByText("Connected")).toBeNull();
      expect(document.body.textContent).not.toMatch(/\bConnected\b/);
      expect(screen.queryByText(/Last update/)).toBeNull();
      expect(statusText("simulated", demo)).toBe("Simulated");
      view.unmount();
    }
  });

  it("only a server-sent connected status outside demo can say Connected", () => {
    const all: ChannelStatus[] = ["demo_data", "needs_approval", "available_on_request", "ready_to_set_up", "simulated", "connected"];
    for (const s of all) {
      expect(statusText(s, true)).not.toBe("Connected");
      if (s !== "connected") expect(statusText(s, false)).not.toBe("Connected");
    }
  });

  it("never shows Ready to set up for the demo catalogue's statuses", async () => {
    open("hq_owner", res([channel(), own, chat]));
    await screen.findByRole("heading", { name: "Alpha App" });
    expect(screen.queryByText("Ready to set up")).toBeNull();
  });

  it("lets HQ send a we-use-this request with no password field anywhere", async () => {
    const { calls } = open("hq_owner", res([chat]), {
      "POST /channels/chat_x/requests": { status: 201, body: { channel_key: "chat_x", requested_at: "2026-12-25T09:00:00Z" } },
    });
    await userEvent.click(await screen.findByRole("button", { name: "We use this" }));
    expect(document.querySelector('input[type="password"]')).toBeNull();
    const form = screen.getByRole("form", { name: "We use Chat X" });
    expect(within(form).getByText(/never ask for a password/)).toBeInTheDocument();
    await userEvent.type(within(form).getByLabelText("Contact name"), "Made-up Person");
    await userEvent.type(within(form).getByLabelText("Email"), "person@example.test");
    await userEvent.click(within(form).getByRole("button", { name: /Send request/ }));
    expect(await screen.findByText(/^Requested on .*Only the first request of the day is kept/)).toBeInTheDocument();
    const post = calls.find((c) => c.method === "POST");
    expect(post?.path).toBe("/channels/chat_x/requests");
    expect(post?.body).toEqual({ contact_name: "Made-up Person", contact_email: "person@example.test", note: "" });
    expect(document.querySelector('input[type="password"]')).toBeNull();
  });

  it("asks for an email or a phone before sending", async () => {
    const { calls } = open("hq_owner", res([chat]));
    await userEvent.click(await screen.findByRole("button", { name: "We use this" }));
    const form = screen.getByRole("form", { name: "We use Chat X" });
    await userEvent.type(within(form).getByLabelText("Contact name"), "Made-up Person");
    await userEvent.click(within(form).getByRole("button", { name: /Send request/ }));
    expect(await screen.findByText(/Give an email or a phone number/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("shows when HQ already asked for a system", async () => {
    open("hq_owner", res([{ ...chat, requested_at: "2026-12-20T09:00:00Z" }]));
    expect(await screen.findByTestId("requested")).toHaveTextContent("Requested on");
    expect(screen.queryByRole("button", { name: "We use this" })).toBeNull();
  });

  it("a franchisee owner sees the cards but no request form", async () => {
    open("franchisee_owner", res([chat, own]));
    expect(await screen.findByRole("heading", { name: "Chat X" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "We use this" })).toBeNull();
    expect(within(screen.getByTestId("side-nav")).getByRole("link", { name: "Channels" })).toBeInTheDocument();
    expect(document.querySelector('input[type="password"]')).toBeNull();
  });

  it("a location manager has no Channels page or nav link", async () => {
    open("location_manager", res([chat]));
    expect(await screen.findByTestId("side-nav")).toBeInTheDocument();
    expect(within(screen.getByTestId("side-nav")).queryByRole("link", { name: "Channels" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Chat X" })).toBeNull();
  });

  it("stacks cards in one column on a phone (no fixed widths)", async () => {
    open("hq_owner", res([channel(), own]));
    const heading = await screen.findByRole("heading", { name: "Alpha App" });
    const grid = heading.closest(".grid")!;
    expect(grid.className).toContain("md:grid-cols-2");
    expect(grid.className).not.toMatch(/(^|\s)grid-cols-[2-9]/);
    expect(document.body.innerHTML).not.toMatch(/\bw-\[\d{3,}px\]|min-w-\[\d{3,}px\]/);
  });
});

it("says the cards are not updated when the re-read after a request fails", async () => {
  let down = false;
  open("hq_owner", res([chat]), {
    "GET /channels": () => (down ? { status: 503 } : { body: res([chat]) }),
    "POST /channels/chat_x/requests": () => {
      down = true;
      return { status: 201, body: { channel_key: "chat_x", requested_at: "2026-12-25T09:00:00Z" } };
    },
  });
  await userEvent.click(await screen.findByRole("button", { name: "We use this" }));
  const form = screen.getByRole("form", { name: "We use Chat X" });
  await userEvent.type(within(form).getByLabelText("Contact name"), "Made-up Person");
  await userEvent.type(within(form).getByLabelText("Email"), "person@example.test");
  await userEvent.click(within(form).getByRole("button", { name: /Send request/ }));
  expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
  expect(screen.getByText(/^Requested on .*Only the first request of the day is kept/)).toBeInTheDocument();
});

describe("we use this: a lost answer", () => {
  async function send(extra: Record<string, unknown>) {
    const mock = open("hq_owner", res([chat]), extra);
    await userEvent.click(await screen.findByRole("button", { name: "We use this" }));
    expect(screen.getByLabelText("Contact name")).toHaveFocus();
    await userEvent.type(screen.getByLabelText("Contact name"), "Made-up Person");
    await userEvent.type(screen.getByLabelText("Email"), "person@example.test");
    await userEvent.click(screen.getByRole("button", { name: "Send request" }));
    return { ...mock, posts: () => mock.calls.filter((c) => c.method === "POST") };
  }
  const saved = () => ({ body: res([{ ...chat, requested_at: "2026-12-25T09:00:00Z" }]) });

  it("reads the list again and shows the request that did arrive", async () => {
    let there = false;
    const { posts } = await send({
      "GET /channels": () => (there ? saved() : { body: res([chat]) }),
      "POST /channels/chat_x/requests": () => {
        there = true;
        return { status: 502 };
      },
    });
    const line = await screen.findByTestId("requested");
    expect(line).toHaveTextContent("Requested on");
    expect(line).toHaveFocus();
    expect(posts()).toHaveLength(1);
  });

  it("says it has not gone through so far, and keeps what was typed", async () => {
    const { posts } = await send({ "POST /channels/chat_x/requests": { status: 500 } });
    expect(await screen.findByText(/This has not gone through so far/)).toBeInTheDocument();
    expect(screen.queryByText(/^Requested on .*Only the first request of the day is kept/)).not.toBeInTheDocument();
    expect(screen.getByLabelText("Contact name")).toHaveValue("Made-up Person");
    expect(posts()).toHaveLength(1);
  });

  it("locks the form while unknown, and Check again only reads", async () => {
    let state: "fine" | "down" | "saved" = "fine";
    const { posts } = await send({
      "GET /channels": () => (state === "down" ? { status: 503 } : state === "saved" ? saved() : { body: res([chat]) }),
      "POST /channels/chat_x/requests": () => {
        state = "down";
        return { status: 500 };
      },
    });
    const again = await screen.findByRole("button", { name: "Check again" });
    expect(screen.getByText(/We couldn't confirm what happened/)).toBeInTheDocument();
    expect(screen.getByLabelText("Email")).toHaveAttribute("readonly");
    state = "saved";
    await userEvent.click(again);
    expect(await screen.findByTestId("requested")).toHaveTextContent("Requested on");
    expect(posts()).toHaveLength(1);
  });

  it("shows a refusal and lets the person correct it", async () => {
    await send({ "POST /channels/chat_x/requests": { status: 422, body: { detail: [{ msg: "Value error, email does not look right" }] } } });
    expect(await screen.findByText("email does not look right")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Send request" })).toBeEnabled();
  });
});

it("links each mistake to its field and focuses the first", async () => {
  const { calls } = open("hq_owner", res([chat]));
  await userEvent.click(await screen.findByRole("button", { name: "We use this" }));
  await userEvent.type(screen.getByLabelText("Phone"), "12");
  await userEvent.click(screen.getByRole("button", { name: "Send request" }));
  await waitFor(() => expect(screen.getByLabelText("Contact name")).toHaveFocus());
  expect(screen.getByLabelText("Contact name")).toHaveAccessibleDescription("Enter a contact name.");
  expect(screen.getByLabelText("Phone")).toHaveAccessibleDescription(/Enter a phone number/);
  expect(calls.some((c) => c.method === "POST")).toBe(false);
});
