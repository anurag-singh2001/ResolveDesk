import { describe, expect, it, vi } from "vitest";
import type { ViteDevServer } from "vite";
import { developerActivity } from "../../developerActivity";

async function request(address: string, headers: Record<string, string>) {
  const use = vi.fn();
  const plugin = developerActivity("missing-directory-for-docs-test");
  if (typeof plugin.configureServer !== "function") throw new Error("Missing dev middleware");
  await plugin.configureServer({ middlewares: { use } } as unknown as ViteDevServer);
  const [path, handler] = use.mock.calls[0];
  expect(path).toBe("/__developer/activity");
  const res = { writeHead: vi.fn().mockReturnThis(), end: vi.fn() };
  await handler({ method: "GET", url: "/", socket: { remoteAddress: address }, headers }, res);
  expect(res.end).toHaveBeenCalledWith();
  return res.writeHead.mock.calls[0][0];
}

describe("local commit history", () => {
  const local = { "x-resolvedesk-docs": "local" };
  it("rejects remote, cross-site and unmarked requests", async () => {
    expect(await request("192.0.2.1", local)).toBe(404);
    expect(await request("127.0.0.1", { ...local, "sec-fetch-site": "cross-site" })).toBe(404);
    expect(await request("::1", {})).toBe(404);
  });

  it("reports missing Git history without exposing the process error", async () => {
    expect(await request("::1", local)).toBe(503);
  });
});
