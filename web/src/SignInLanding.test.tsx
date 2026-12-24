import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { App } from "./App";
import { AuthProvider } from "./auth/session";
import type { Role } from "./api/types";
import { makeMe, mockFetch, seedSession } from "./test/utils";

function signedInAt(role: Role, from: string) {
  seedSession();
  mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /orders": { body: [] },
    "GET /cases/queue": { body: [] },
    "GET /cases": { body: [] },
    "GET /approvals": { body: [] },
  });
  render(
    <MemoryRouter initialEntries={[{ pathname: "/login", state: { from } }]}>
      <AuthProvider>
        <App />
      </AuthProvider>
    </MemoryRouter>,
  );
}

describe("landing after sign-in", () => {
  it("sends a customer home instead of to a staff page left in the tab", async () => {
    signedInAt("customer", "/queue");
    expect(await screen.findByRole("heading", { name: "My orders" })).toBeInTheDocument();
    expect(screen.queryByText("Page not found")).not.toBeInTheDocument();
  });

  it("sends staff home instead of to a customer page left in the tab", async () => {
    signedInAt("location_manager", "/orders/abc");
    expect(await screen.findByRole("heading", { name: "Cases to handle" })).toBeInTheDocument();
  });

  it("still returns a person to a page their role can open", async () => {
    signedInAt("customer", "/cases");
    expect(await screen.findByRole("heading", { name: "My cases" })).toBeInTheDocument();
  });
});
