import { screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import type { Case, Role } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const one = (id: string, stage: string, order_ref: string): Case => ({
  id, order_ref, stage, transaction_id: "t-1", category: "late_delivery", message: `Message ${id}`, action: null, amount_paise: null, proposal_id: null, created_at: "2026-10-25T10:00:00Z",
});
const list = [one("c-1", "escalated", "O1"), one("c-2", "confirmed", "O2")];

function open(role: Role, path: string, cases: () => { status?: number; body?: unknown } = () => ({ body: list })) {
  seedSession();
  mockFetch({ "GET /me": { body: makeMe(role) }, "GET /cases": cases, "GET /cases/c-1": { body: list[0] }, "GET /cases/c-1/timeline": { body: [] } });
  return renderApp(path);
}
const user = userEvent.setup();

describe("cases page", () => {
  it("reads the stage from the address, and clears it", async () => {
    open("hq_owner", "/cases?stage=confirmed");
    expect(await screen.findByText("O2")).toBeInTheDocument();
    expect(screen.queryByText("O1")).not.toBeInTheDocument();
    expect(screen.getByLabelText("Stage")).toHaveValue("confirmed");
    await user.click(screen.getByRole("button", { name: "Clear filters" }));
    expect(await screen.findByText("O1")).toBeInTheDocument();
    expect(screen.getByLabelText("Stage")).toHaveFocus();
  });

  it("ignores a stage the address gets wrong", async () => {
    open("hq_owner", "/cases?stage=nonsense");
    expect(await screen.findByText("O1")).toBeInTheDocument();
    expect(screen.getByLabelText("Stage")).toHaveValue("");
  });

  it("tells no match apart from no cases", async () => {
    open("location_manager", "/cases");
    await user.selectOptions(await screen.findByLabelText("Stage"), "declined");
    expect(await screen.findByRole("heading", { name: "No cases at this stage" })).toBeInTheDocument();
    await user.click(screen.getAllByRole("button", { name: "Clear filters" })[1]);
    expect(await screen.findByText("O1")).toBeInTheDocument();
  });

  it("says what will appear when there are none", async () => {
    open("location_manager", "/cases", () => ({ body: [] }));
    expect(await screen.findByRole("heading", { name: "No cases yet" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Clear filters" })).not.toBeInTheDocument();
  });

  it("offers Try again when the list fails to load", async () => {
    let down = true;
    open("hq_owner", "/cases", () => (down ? { status: 503 } : { body: list }));
    expect(await screen.findByText("We couldn't load the cases.")).toBeInTheDocument();
    down = false;
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByText("O1")).toBeInTheDocument();
  });

  it("says when only the newest cases are listed", async () => {
    open("hq_owner", "/cases", () => ({ body: Array.from({ length: 200 }, (_, i) => one(`c-${i}`, "confirmed", `R${i}`)) }));
    expect(await screen.findByText(/Showing the newest 200 cases/)).toBeInTheDocument();
  });

  it("gives a customer the whole list, whatever the address says", async () => {
    open("customer", "/cases?stage=confirmed");
    expect(await screen.findByText("O1")).toBeInTheDocument();
    expect(screen.queryByLabelText("Stage")).not.toBeInTheDocument();
  });
});
