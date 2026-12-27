import { expect, it } from "vitest";
import { decidedText } from "./decided";

const d = { decision: "approved", mode: "human", decided_at: "2026-12-27T10:00:00Z", name: "Dev Shah", by_me: false };

it("names the person, the reader, the rules or nobody, and never says money moved", () => {
  expect(decidedText(d)).toMatch(/^Approved by Dev Shah on /);
  expect(decidedText({ ...d, by_me: true, decision: "rejected" })).toMatch(/^Rejected by you on /);
  expect(decidedText({ ...d, mode: "auto", name: null })).toMatch(/^Approved automatically under your rules on /);
  expect(decidedText({ ...d, name: null })).toMatch(/account was removed on /);
  expect(decidedText(d)).not.toMatch(/paid|refunded|sent/i);
});
