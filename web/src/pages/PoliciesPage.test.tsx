import { fireEvent, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { api } from "../api/endpoints";
import type { PdfDeadline, PdfRetention, PolicyDoc, Role, RulesSummary } from "../api/types";
import { makeMe, mockFetch, renderApp, seedSession } from "../test/utils";

const HOSTILE = '<script>window.__pwned = 1</script><img src=x onerror="window.__pwned = 1"> **bold** [x](javascript:alert(1))';

const docs: PolicyDoc[] = [
  {
    id: "late_delivery_v3",
    title: "Late delivery policy",
    topic: "late_delivery",
    version: 3,
    in_force_from: "2026-09-01",
    in_force_to: null,
    scope: "org",
    sections: [
      { id: "2.1", anchor: "late_delivery_v3-2.1", title: "More than 45 minutes late", text: "We offer a voucher.\n\n- Up to Rs 150\n- Once per order" },
      { id: "2.2", anchor: "late_delivery_v3-2.2", title: HOSTILE, text: HOSTILE },
    ],
  },
];

const line = { approval_text: null, max_paise: null, percent: null, min_minutes_late: null, label: null };
const rules: RulesSummary = {
  language: "en",
  pack_name: "Cloud kitchen",
  pack_version: 1,
  pack_updated: "2026-10-01",
  settings_updated: "2026-10-20",
  in_force_since: "2026-10-20",
  in_force_text: "These rules have been in force since 20 Oct 2026.",
  categories: [
    {
      category: "wrong_item",
      title: "You got the wrong item",
      decided_by: "mixed",
      setting_keys: ["voucher_max_paise"],
      notes: ["If you already had 3 refunds or vouchers in the last 30 days, a team member decides instead."],
      tiers: [],
      options: [
        { ...line, code: "voucher", kind: "voucher", text: "A voucher up to the value of your order, at most ₹150.00.", approval: "instant", approval_text: "Usually instant.", max_paise: 15000, percent: 100 },
        { ...line, code: "refund_50pct", kind: "refund", text: "A refund of up to 50% of your order, never more than you paid.", approval: "team", approval_text: "After a team member approves it.", percent: 50 },
      ],
    },
    {
      category: "late_delivery",
      title: "Your order is late",
      decided_by: "mixed",
      setting_keys: [],
      notes: [],
      options: [],
      tiers: [
        { ...line, code: "apology", kind: "apology", text: "We apologise and note it with the team.", approval: null, min_minutes_late: 0, label: "0 minutes late or more" },
        { ...line, code: "refund", kind: "refund", text: "A refund of up to 50% of your order, never more than you paid.", approval: "team", approval_text: "After a team member approves it.", percent: 50, min_minutes_late: 45, label: "45 minutes late or more" },
      ],
    },
  ],
  settings: [],
};

function setup(role: Role, summary: RulesSummary = rules) {
  seedSession();
  return mockFetch({
    "GET /me": { body: makeMe(role) },
    "GET /policies": { body: docs },
    "GET /policies/rules-summary": { body: summary },
    "GET /orders": { body: [] },
    "GET /approvals": { body: [] },
    "GET /cases/queue": { body: [] },
    "GET /meta/privacy": { body: { name: "", email: "" } },
  });
}

const pdf = { ...docs[0], id: "pdf_demo", title: "Returns SOP", sections: [] };
const pages = [HOSTILE, "Returns are free.\nReturns require a receipt."];
const reviewToken = "b".repeat(64);
const deadline: PdfDeadline = {
  updated_at: "2026-09-01T00:00:00.123456Z",
  doc_key: pdf.id, version: pdf.version, reason: "draft_expired", draft_expires_at: "2026-09-30T12:00:00Z",
  cutoff: "2026-09-30T12:00:00Z", due_at: "2026-10-07T12:00:00Z", purged_at: null, hold: null,
};
const preview: PdfRetention = {
  as_of: "2026-09-20T12:00:00Z", days: 7, enabled: false, due: 0, overdue: 0, purged: 0,
  needs_review: 0, held: 0, documents: [deadline],
};

function setupReview({ reviewable = true, conflict = false, unavailable = false, concurrentRevoke = false, topic = pdf.topic } = {}) {
  let status = "draft";
  const managed = () => ({
    ...pdf, topic, doc_key: pdf.id, source_type: "pdf", status, page_count: 2, chunk_count: 2, reviewable,
    category: null, reviewed_at: null, has_public_passage: false,
  });
  seedSession();
  const { calls } = mockFetch({
    "GET /me": { body: makeMe("hq_owner") },
    "GET /meta/categories": { body: { categories: ["late_delivery", "wrong_item"], free_text: false } },
    "GET /policies": () => ({ body: status === "published" ? [...docs, pdf] : docs }),
    "GET /policies/rules-summary": { body: rules },
    "GET /policies/scopes": { body: { brands: [], locations: [] } },
    "GET /policies/manage": () => ({ body: [managed()] }),
    "GET /policies/retention": { body: preview },
    "GET /policies/pdf_demo/review": () => unavailable ? { status: 403 } : {
      body: { ...managed(), pages, review_token: reviewToken, content_hash: "a".repeat(64) },
    },
    "POST /policies/pdf_demo/publish": () => {
      if (conflict) { status = "revoked"; return { status: 409 }; }
      status = "published";
      const published = managed();
      if (concurrentRevoke) status = "revoked";
      return { body: published };
    },
    "POST /policies/pdf_demo/revoke": () => { status = "revoked"; return { body: managed() }; },
  });
  renderApp("/policies");
  return { user: userEvent.setup(), calls };
}

describe("PDF retention", () => {
  const changedAt = "2026-09-20T12:00:00.234567Z";
  function setupRetention(state = preview, fail = false, conflict = false, publishedLegacy = false) {
    seedSession();
    const draft = { ...pdf, scope_key: "org", doc_key: pdf.id, source_type: "pdf", status: "draft", reviewable: true, page_count: 2 };
    const published = { ...draft, category: "policy", status: "published", version: 2 };
    const older = [
      { ...published, doc_key: "pdf_previous" },
      { ...published, doc_key: "pdf_other_scope", scope_key: "brand:other" },
      { ...published, doc_key: "pdf_other_category", category: "sop" },
    ];
    const { fn, calls } = mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /policies": { body: [] },
      "GET /policies/manage": { body: publishedLegacy ? [{ ...draft, status: "published" }] : [draft, ...older] },
      "GET /policies/retention": () => fail ? { status: 503 } : { body: {
        ...state, documents: [...state.documents, ...older.map(({ doc_key, version }) =>
          ({ ...deadline, doc_key, version, cutoff: null, draft_expires_at: null, due_at: null, reason: null }))],
      } },
      "PUT /policies/retention": ({ body }) => {
        state = { ...state, ...(body as { days: number }) };
        return { body: state };
      },
      "PUT /policies/pdf_demo/hold": ({ body }) => {
        const { hold } = body as Pick<PdfDeadline, "hold">;
        if (conflict) {
          state = { ...state, documents: [{ ...state.documents[0], updated_at: changedAt }] };
          return { status: 409 };
        }
        state = { ...state, held: hold ? 1 : 0, documents: [{ ...state.documents[0], hold,
          updated_at: hold ? changedAt : "2026-09-20T12:01:00Z" }] };
        return { body: state };
      },
      "GET /policies/pdf_demo/review": { body: { ...draft, pages, review_token: reviewToken, content_hash: "a".repeat(64) } },
      "POST /policies/pdf_demo/publish": { body: published },
    });
    renderApp("/policies");
    return { user: userEvent.setup(), calls, fn };
  }

  it("uses server deadlines and permits only whole days in range", async () => {
    const { calls, user } = setupRetention();
    const input = await screen.findByLabelText("Retention days");
    expect(input).toHaveValue(7);
    expect(screen.getByText(/Draft retires/)).toHaveTextContent("2026-09-30 12:00:00 UTC");
    expect(screen.getByText(/Cleanup due/)).toHaveTextContent("2026-10-07 12:00:00 UTC");
    expect(screen.getByText("Cleanup disabled")).toBeVisible();
    const save = screen.getByRole("button", { name: "Save retention" });
    for (const value of ["0", "1.5", "31"]) {
      fireEvent.change(input, { target: { value } });
      expect(save).toBeDisabled();
    }
    fireEvent.change(input, { target: { value: "30" } });
    await user.click(save);
    expect(await screen.findByText(/for 30 days after retirement/)).toBeVisible();
    expect(calls.filter((call) => call.method !== "GET")).toEqual([
      expect.objectContaining({ method: "PUT", path: "/policies/retention", body: { days: 30 } }),
    ]);
  });

  it("hides expired review, warns on overdue cleanup and makes hold release explicit", async () => {
    const { calls, user } = setupRetention({ ...preview, overdue: 1, needs_review: 1, as_of: deadline.cutoff! });
    expect(await screen.findByText(/Cleanup is overdue/)).toBeVisible();
    expect(screen.getByText(/deadlines cannot be verified/)).toBeVisible();
    expect(screen.queryByRole("button", { name: "Review draft" })).toBeNull();
    const card = screen.getByText("Retired", { selector: "p" }).parentElement!;
    await user.selectOptions(within(card).getByLabelText("Deletion hold"), "legal");
    await user.click(within(card).getByRole("button", { name: "Save hold" }));
    const held = (await screen.findByText("Legal hold")).parentElement!;
    await user.selectOptions(within(held).getByLabelText("Deletion hold"), "");
    expect(screen.getByText(/Once released/)).toBeVisible();
    await user.click(screen.getByRole("button", { name: "Release hold" }));
    expect(calls.filter((call) => call.path.endsWith("/hold")).map((call) => call.body))
      .toEqual([{ hold: "legal", expected_updated_at: deadline.updated_at }, { hold: null, expected_updated_at: changedAt }]);
    expect(screen.queryByText("Legal hold")).toBeNull();
  });

  it("refreshes and discards a stale release without retrying it when another tab changed the record", async () => {
    const { user, calls } = setupRetention({ ...preview, documents: [{ ...deadline, hold: "legal" }] }, false, true);
    const card = (await screen.findByText("Legal hold")).parentElement!;
    await user.selectOptions(within(card).getByLabelText("Deletion hold"), "");
    await user.click(screen.getByRole("button", { name: "Release hold" }));
    expect(await screen.findByText(/record changed since the preview/)).toBeVisible();
    expect(within(screen.getByText("Legal hold").parentElement!).getByLabelText("Deletion hold")).toHaveValue("legal");
    expect(screen.queryByRole("button", { name: "Release hold" })).toBeNull();
    expect(calls.filter((call) => call.method === "PUT")).toHaveLength(1);
  });

  it("keeps withdrawal available when a published legacy deadline needs review", async () => {
    setupRetention({ ...preview, needs_review: 1, documents: [{
      ...deadline, cutoff: null, due_at: null, draft_expires_at: null, reason: "needs_review",
    }] }, false, false, true);
    expect(await screen.findByText("Retirement deadline needs review.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Revoke" })).toBeEnabled();
  });

  it("never invents missing deadlines", async () => {
    setupRetention(preview, true);
    expect(await screen.findByText(/PDF deadlines are unavailable/)).toBeVisible();
    expect(screen.queryByLabelText("Retention days")).toBeNull();
    expect(screen.queryByRole("button", { name: "Review draft" })).toBeNull();
  });

  it("only replaces a matching version after an explicit selection and fresh confirmation", async () => {
    const { user, fn } = setupRetention();
    await user.click(await screen.findByRole("button", { name: "Review draft" }));
    await user.selectOptions(await screen.findByLabelText("Document category"), "policy");
    const picker = screen.getByLabelText(/Replace published PDF/);
    expect(picker).toHaveValue("");
    expect(within(picker).getAllByRole("option")).toHaveLength(2);
    const check = screen.getByLabelText(/I compared every page/);
    await user.click(check);
    await user.selectOptions(picker, "pdf_previous");
    expect(check).not.toBeChecked();
    await user.click(check);
    await user.click(screen.getByRole("button", { name: "Publish for staff" }));
    expect(fn.mock.calls.some(([url]) => String(url).endsWith("/publish?replaces=pdf_previous"))).toBe(true);
  });
});

describe("policies page", () => {
  it("shows exactly which rule a Policy can support, while SOP and catalogue publication stays separate", async () => {
    const { user } = setupReview({ topic: "case_wrong_item" });
    await user.click(await screen.findByRole("button", { name: "Review draft" }));
    const category = await screen.findByLabelText("Document category");
    await user.selectOptions(category, "policy");
    expect(screen.getByText(/Case rule · Wrong item/)).toHaveTextContent(/own matching case/);
    await user.selectOptions(category, "sop");
    expect(screen.getByText(/SOP and catalogue approvals are for future use only/)).toBeInTheDocument();
    expect(screen.getByLabelText(/Approve one passage/)).not.toBeChecked();
  });

  it("publishes for staff only after review and refreshes the reading list on publish and revoke", async () => {
    const { calls, user } = setupReview();
    const review = await screen.findByRole("button", { name: "Review draft" });
    expect(screen.getByText(/2 pages · 2 chunks/)).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: pdf.title })).toBeNull();
    expect(calls.some((call) => call.path.endsWith("/review"))).toBe(false);
    await user.click(review);
    const publish = await screen.findByRole("button", { name: "Publish for staff" });
    expect(screen.getByLabelText("Extracted text on page 1")).toHaveValue(HOSTILE);
    expect(screen.getByTestId("pdf-policy-manager").querySelector("script,img")).toBeNull();
    expect(screen.getByText("a".repeat(64))).toBeInTheDocument();
    expect(screen.getByText("Whole business", { selector: "dd" })).toBeInTheDocument();
    expect(screen.getByText("Draft · v3")).toBeInTheDocument();
    expect(screen.queryByLabelText("Public display title")).toBeNull();
    await user.selectOptions(screen.getByLabelText("Document category"), "sop");
    expect(publish).toBeDisabled();
    await user.click(screen.getByLabelText(/I compared every page/));
    await user.click(publish);
    expect(await screen.findByRole("link", { name: pdf.title })).toBeInTheDocument();
    expect(calls.find((call) => call.path.endsWith("/publish"))?.body).toEqual({
      category: "sop", review_token: reviewToken, confirmed_original: true,
    });
    await user.click(await screen.findByRole("button", { name: "Revoke" }));
    await user.click(screen.getByRole("button", { name: "Revoke document" }));
    await screen.findByText("Returns SOP has been revoked.");
    expect(screen.queryByRole("link", { name: pdf.title })).toBeNull();
    expect(screen.queryByRole("region", { name: pdf.title })).toBeNull();
    expect(screen.getByRole("link", { name: docs[0].title })).toBeInTheDocument();
  });

  it("approves only one exact, unambiguous passage on the chosen page with a safe display title", async () => {
    const { calls, user } = setupReview();
    await user.click(await screen.findByRole("button", { name: "Review draft" }));
    await user.selectOptions(await screen.findByLabelText("Document category"), "catalogue");
    await user.click(screen.getByLabelText(/I compared every page/));
    await user.click(screen.getByLabelText(/Approve one passage/));
    const publish = screen.getByRole("button", { name: "Publish and approve passage" });
    const title = screen.getByLabelText("Public display title");
    await user.type(title, "file.pdf");
    expect(title).toHaveAttribute("aria-invalid", "true");
    await user.click(screen.getByRole("button", { name: "Next" }));
    const passage = screen.getByLabelText("Exact passage from page 2");
    fireEvent.change(passage, { target: { value: "Returns are guaranteed" } });
    expect(screen.getByText(/Copy the exact wording/)).toBeInTheDocument();
    fireEvent.change(passage, { target: { value: "Returns" } });
    expect(screen.getByText(/appears more than once/)).toBeInTheDocument();
    fireEvent.change(passage, { target: { value: "x".repeat(1201) } });
    expect(screen.getByText(/Shorten the passage/)).toBeInTheDocument();
    const source = screen.getByLabelText("Extracted text on page 2") as HTMLTextAreaElement;
    source.setSelectionRange(0, 17);
    await user.click(screen.getByRole("button", { name: "Use selected text" }));
    expect(passage).toHaveValue("Returns are free.");
    expect(publish).toBeDisabled();
    fireEvent.change(title, { target: { value: "Returns ²" } });
    expect(publish).toBeDisabled();
    fireEvent.change(title, { target: { value: "Returns २" } });
    expect(publish).toBeEnabled();
    fireEvent.change(title, { target: { value: "  Returns & exchanges  " } });
    expect(publish).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Previous" }));
    expect(screen.getByLabelText("Exact passage from page 1")).toHaveValue("");
    expect(publish).toBeDisabled();
    await user.selectOptions(screen.getByLabelText("Review page"), "2");
    fireEvent.change(screen.getByLabelText("Exact passage from page 2"), { target: { value: " Returns are free. " } });
    await user.click(publish);
    await screen.findByText(/Publication recorded for Returns SOP/);
    expect(calls.find((call) => call.path.endsWith("/publish"))?.body).toEqual({
      category: "catalogue", review_token: reviewToken, confirmed_original: true,
      public_passage: { title: "Returns & exchanges", page: 2, excerpt: "Returns are free." },
    });
  });

  it("uses the latest status when another reviewer revokes immediately after publication", async () => {
    const { user } = setupReview({ concurrentRevoke: true });
    await user.click(await screen.findByRole("button", { name: "Review draft" }));
    await user.selectOptions(await screen.findByLabelText("Document category"), "policy");
    await user.click(screen.getByLabelText(/I compared every page/));
    await user.click(screen.getByRole("button", { name: "Publish for staff" }));
    await screen.findByText(/Publication recorded for Returns SOP/);
    expect(screen.getByText("Withdrawn from staff browsing.")).toBeInTheDocument();
    expect(screen.queryByText("Returns SOP is published.")).toBeNull();
    expect(screen.queryByRole("link", { name: pdf.title })).toBeNull();
  });

  it("discards cancelled reviews and stops a stale review after withdrawal", async () => {
    const { calls, user } = setupReview({ conflict: true });
    await user.click(await screen.findByRole("button", { name: "Review draft" }));
    await user.click(await screen.findByLabelText(/I compared every page/));
    await user.click(screen.getByRole("button", { name: "Cancel review" }));
    expect(calls.some((call) => call.method === "POST")).toBe(false);
    await user.click(screen.getByRole("button", { name: "Review draft" }));
    expect(await screen.findByLabelText(/I compared every page/)).not.toBeChecked();
    await user.selectOptions(screen.getByLabelText("Document category"), "policy");
    await user.click(screen.getByLabelText(/I compared every page/));
    await user.click(screen.getByRole("button", { name: "Publish for staff" }));
    expect(await screen.findByText(/review is no longer valid/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Extracted text on page 1")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Refresh documents" }));
    expect(await screen.findByText("Withdrawn from staff browsing.")).toBeInTheDocument();
    expect(calls.filter((call) => call.path.endsWith("/publish"))).toHaveLength(1);
  });

  it("offers revocation instead of publication for an older unverifiable draft", async () => {
    const { user, calls } = setupReview({ reviewable: false });
    expect(await screen.findByText(/upload the original again/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Review draft" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Revoke" }));
    await user.click(screen.getByRole("button", { name: "Revoke document" }));
    await screen.findByText("Returns SOP has been revoked.");
    expect(calls.some((call) => call.path.endsWith("/review"))).toBe(false);
  });

  it("hides the form when the reviewer has lost access", async () => {
    const { user } = setupReview({ unavailable: true });
    await user.click(await screen.findByRole("button", { name: "Review draft" }));
    expect(await screen.findByText(/permission to do that/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Document category")).toBeNull();
  });

  it("shows PDF management to the HQ owner", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /policies": { body: docs },
      "GET /policies/rules-summary": { body: rules },
      "GET /policies/manage": { body: [] },
      "GET /policies/scopes": { body: { brands: [{ slug: "brand-a", name: "Brand A" }], locations: [{ slug: "location-a", name: "Location A" }] } },
    });
    renderApp("/policies");
    expect(await screen.findByRole("heading", { name: "Business PDF policies" })).toBeInTheDocument();
    expect(screen.getByLabelText(/^PDF file/)).toHaveAttribute("accept", "application/pdf,.pdf");
    expect(screen.getByText(/The full PDF stays private/i)).toBeInTheDocument();
  });

  it.each(["customer", "location_manager", "franchisee_owner"] as const)("keeps PDF management away from %s", async (role) => {
    const { calls } = setup(role);
    renderApp("/policies");
    await screen.findByRole("heading", { name: role === "customer" ? "Our policies" : "Policies" });
    expect(screen.queryByTestId("pdf-policy-manager")).toBeNull();
    expect(calls.some((call) => /\/(manage|review|retention|hold)$/.test(call.path))).toBe(false);
  });

  it("does not show publish or revoke controls for canonical Markdown policies", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /policies": { body: docs },
      "GET /policies/rules-summary": { body: rules },
      "GET /policies/scopes": { body: { brands: [], locations: [] } },
      "GET /policies/manage": {
        body: [{
          doc_key: "late_delivery_v3",
          title: "Late delivery policy",
          topic: "late_delivery",
          version: 3,
          in_force_from: "2026-09-01",
          in_force_to: null,
          scope: "org",
          status: "published",
          page_count: null,
          chunk_count: 3,
          source_type: "markdown",
        }],
      },
    });
    renderApp("/policies");
    await screen.findByRole("heading", { name: "Business PDF policies" });
    expect(await screen.findByText("No business PDFs uploaded yet")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Revoke" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Publish" })).toBeNull();
  });

  it("uploads the PDF as multipart metadata and explains the draft is not searchable", async () => {
    const requests = mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /meta/categories": { body: { categories: ["late_delivery", "wrong_item"], free_text: false } },
      "GET /policies": { body: docs },
      "GET /policies/rules-summary": { body: rules },
      "GET /policies/manage": { body: [] },
      "GET /policies/scopes": { body: { brands: [], locations: [] } },
      "POST /policies/uploads": { status: 201, body: { doc_key: "late_policy", title: "Late policy", status: "draft", page_count: 2, chunk_count: 4 } },
    });
    seedSession();
    renderApp("/policies");
    await screen.findByRole("heading", { name: "Business PDF policies" });
    const user = userEvent.setup();
    await user.upload(screen.getByLabelText(/^PDF file/), new File(["policy text"], "policy.pdf", { type: "application/pdf" }));
    fireEvent.change(screen.getByLabelText("Document title"), { target: { value: "Late policy" } });
    const rule = screen.getByLabelText("Case rule (optional)");
    expect(rule).toHaveValue("");
    fireEvent.change(screen.getByLabelText("Topic key"), { target: { value: "delivery_reference" } });
    expect(rule).toHaveValue("");
    await user.selectOptions(rule, "late_delivery");
    expect(screen.getByLabelText("Topic key")).toHaveValue("case_late_delivery");
    fireEvent.submit(screen.getByRole("button", { name: "Upload PDF for review" }).closest("form") as HTMLFormElement);
    expect(await screen.findByText(/Indexed 2 pages in 4 chunks.*not searchable/i)).toBeInTheDocument();
    const upload = requests.calls.find((call) => call.path === "/policies/uploads");
    expect(upload?.body).toBeInstanceOf(FormData);
    expect((upload?.body as FormData).get("file")).toBeInstanceOf(File);
    expect((upload?.body as FormData).get("scope")).toBe("org");
    expect((upload?.body as FormData).get("topic")).toBe("case_late_delivery");
    expect(screen.getByLabelText("Topic key")).toHaveValue("");
    expect(rule).toHaveValue("");
  });

  describe("one upload form is one draft", () => {
    const draft = { ...pdf, doc_key: "late_1", title: "Late policy", version: 1, source_type: "pdf", status: "draft", reviewable: true, page_count: 2, chunk_count: 4 };
    type Reply = { status?: number; body?: unknown };

    async function send(answers: { post: Reply; read: Reply }) {
      vi.spyOn(crypto, "randomUUID").mockReturnValue("11111111-2222-4333-8444-555555555555");
      seedSession();
      const { calls } = mockFetch({
        "GET /me": { body: makeMe("hq_owner") },
        "GET /policies": { body: docs },
        "GET /policies/rules-summary": { body: rules },
        "GET /policies/manage": { body: [] },
        "GET /policies/scopes": { body: { brands: [], locations: [] } },
        "POST /policies/uploads": () => answers.post,
        "GET /policies/uploads/11111111-2222-4333-8444-555555555555": () => answers.read,
      });
      renderApp("/policies");
      await screen.findByText("No business PDFs uploaded yet");
      const user = userEvent.setup();
      await user.upload(screen.getByLabelText(/^PDF file/), new File(["text"], "p.pdf", { type: "application/pdf" }));
      fireEvent.change(screen.getByLabelText("Document title"), { target: { value: "Late policy" } });
      fireEvent.change(screen.getByLabelText("Topic key"), { target: { value: "late" } });
      const submit = () => fireEvent.submit(screen.getByLabelText("Document title").closest("form") as HTMLFormElement);
      submit();
      return { user, submit, posts: () => calls.filter((call) => call.method === "POST").map((call) => call.body as FormData) };
    }

    it("finds the draft after a lost answer and does not send twice", async () => {
      const { posts } = await send({ post: { status: 503, body: { detail: "bad gateway" } }, read: { body: draft } });
      expect(await screen.findByText(/Indexed 2 pages in 4 chunks/)).toBeInTheDocument();
      expect(screen.queryByText(/bad gateway/)).toBeNull();
      expect(posts()).toHaveLength(1);
    });

    it("offers it again with the same key when it did not arrive", async () => {
      const answers = { post: { status: 503, body: {} } as Reply, read: { status: 404 } as Reply };
      const { submit, posts } = await send(answers);
      expect(await screen.findByText(/it will count only once/)).toBeInTheDocument();
      expect(screen.getByLabelText("Document title")).toHaveValue("Late policy");
      answers.post = { status: 201, body: draft };
      submit();
      expect(await screen.findByText(/Indexed 2 pages in 4 chunks/)).toBeInTheDocument();
      const [first, second] = posts();
      expect(second.get("idempotency_key")).toBe(first.get("idempotency_key"));
    });

    it("only checks while the outcome is unknown", async () => {
      const answers = { post: { status: 503, body: {} } as Reply, read: { status: 503 } as Reply };
      const { user, posts } = await send(answers);
      const check = await screen.findByRole("button", { name: "Check again" });
      answers.read = { body: draft };
      await user.click(check);
      expect(await screen.findByText(/Indexed 2 pages in 4 chunks/)).toBeInTheDocument();
      expect(posts()).toHaveLength(1);
    });

    it.each(["published", "revoked"])("does not call a document that is already %s a draft", async (status) => {
      await send({ post: { status: 503 }, read: { body: { ...draft, status } } });
      expect(await screen.findByText(new RegExp(`It is already ${status}`))).toBeInTheDocument();
      expect(screen.queryByText(/not searchable/)).toBeNull();
    });

    it("says plainly when indexing failed and nothing was saved", async () => {
      await send({ post: { status: 503, body: { detail: "PDF indexing failed. No draft was saved. Ask an operator to check the local model." } }, read: { status: 404 } });
      expect(await screen.findByText(/^PDF indexing is unavailable/)).toBeInTheDocument();
    });

    it("explains when an earlier upload from this form was saved with other details", async () => {
      await send({ post: { status: 409, body: { detail: "x" } }, read: { body: draft } });
      expect(await screen.findByText(/already saved with other details/)).toBeInTheDocument();
      expect(screen.queryByText(/Indexed/)).toBeNull();
    });
  });

  it("shows documents and sections with an anchor per section, without the version, to a customer", async () => {
    setup("customer");
    renderApp("/policies");
    await screen.findByRole("heading", { name: "Our policies" });
    const section = document.getElementById("late_delivery_v3-2.1");
    expect(section).not.toBeNull();
    expect(within(section as HTMLElement).getByText("Up to Rs 150").tagName).toBe("LI");
    expect(screen.getByTestId("meta-late_delivery_v3")).toHaveTextContent("In force from 2026-09-01");
    expect(screen.getByTestId("meta-late_delivery_v3")).not.toHaveTextContent("Version");
    const link = screen.getAllByRole("link", { name: /2\.1 More than 45 minutes late/ })[0];
    expect(link).toHaveAttribute("href", "#late_delivery_v3-2.1");
  });

  it("shows the version and date in force to staff", async () => {
    setup("hq_owner");
    renderApp("/policies");
    await screen.findByRole("heading", { name: "Policies" });
    expect(screen.getByTestId("meta-late_delivery_v3")).toHaveTextContent("Version 3, in force from 2026-09-01");
  });

  it("renders markup in policy text as inert plain text", async () => {
    setup("customer");
    renderApp("/policies");
    await screen.findByRole("heading", { name: "Our policies" });
    const main = screen.getByRole("main");
    expect(main.querySelector("script")).toBeNull();
    expect(main.querySelector("img")).toBeNull();
    expect(main.querySelector("a[href^='javascript']")).toBeNull();
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
    // The literal characters are visible.
    expect(screen.getAllByText(/<script>window\.__pwned = 1<\/script>/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\*\*bold\*\*/).length).toBeGreaterThan(0);
  });

  it("shows an older version's section when a decision links to it", async () => {
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("customer") },
      "GET /policies": { body: docs },
      "GET /policies/late_delivery_v2/1.4": {
        body: { id: "1.4", anchor: "late_delivery_v2-1.4", title: "Old rule", text: "Older wording.", document_id: "late_delivery_v2", document_title: "Late delivery policy", version: 2, in_force_from: "2026-01-01", in_force_to: "2026-09-01" },
      },
      "GET /orders": { body: [] },
      "GET /meta/privacy": { body: { name: "", email: "" } },
    });
    renderApp("/policies#late_delivery_v2-1.4");
    const card = await screen.findByTestId("older-section");
    expect(card).toHaveTextContent("Version 2, in force from 2026-01-01 until 2026-09-01");
    expect(card).toHaveTextContent("Older wording.");
  });

  it("shows an empty state when nothing is published", async () => {
    seedSession();
    mockFetch({ "GET /me": { body: makeMe("customer") }, "GET /policies": { body: [] }, "GET /orders": { body: [] } });
    renderApp("/policies");
    expect(await screen.findByText("No policies are published yet")).toBeInTheDocument();
  });

  it("shows the rules in plain words to a customer, without setting keys", async () => {
    setup("customer");
    renderApp("/policies");
    const block = await screen.findByTestId("rule-wrong_item");
    expect(screen.getByRole("heading", { name: "Rules in plain words" })).toBeInTheDocument();
    expect(within(block).getByText(/at most ₹150\.00/)).toBeInTheDocument();
    expect(within(block).getByText("After a team member approves it.")).toBeInTheDocument();
    expect(within(screen.getByTestId("rule-late_delivery")).getByText("45 minutes late or more")).toBeInTheDocument();
    expect(screen.getByTestId("rules-in-force")).toHaveTextContent("in force since 20 Oct 2026");
    expect(screen.getByTestId("rules-in-force")).not.toHaveTextContent("version");
    expect(screen.queryByText("Settings behind these rules")).toBeNull();
  });

  it("shows staff the pack version and which level set each setting", async () => {
    setup("hq_owner", {
      ...rules,
      settings: [
        { key: "voucher_max_paise", value: 30000, source: "pack_default" },
        { key: "late_delivery_tiers", value: [{ min_minutes_late: 0, remedy: "apology" }], source: "tenant_override" },
      ],
    });
    renderApp("/policies");
    await screen.findByText("Settings behind these rules");
    expect(screen.getByTestId("rules-in-force")).toHaveTextContent("version 1");
    expect(within(screen.getByTestId("setting-voucher_max_paise")).getByText("Pack default")).toBeInTheDocument();
    expect(within(screen.getByTestId("setting-late_delivery_tiers")).getByText("Tenant override")).toBeInTheDocument();
  });
});

describe("a failed re-read after a revoke", () => {
  function revoke(failing: string[]) {
    let revoked = false;
    const doc = { ...pdf, doc_key: pdf.id, source_type: "pdf", status: "published", page_count: 2, chunk_count: 2, reviewable: true, category: "sop", reviewed_at: null, has_public_passage: false };
    const read = (path: string, body: unknown) => () => (revoked && failing.includes(path) ? { status: 503 } : { body });
    seedSession();
    mockFetch({
      "GET /me": { body: makeMe("hq_owner") },
      "GET /policies": read("/policies", [...docs, pdf]),
      "GET /policies/rules-summary": { body: rules },
      "GET /policies/manage": read("/policies/manage", [doc]),
      "GET /policies/retention": read("/policies/retention", { ...preview, held: 1, documents: [{ ...deadline, hold: "legal" }] }),
      "POST /policies/pdf_demo/revoke": () => {
        revoked = true;
        return { body: doc };
      },
    });
    renderApp("/policies");
  }

  it("hides holds and deadlines that may be out of date", async () => {
    revoke(["/policies/retention"]);
    expect(await screen.findByText("Legal hold")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Revoke" }));
    await userEvent.click(screen.getByRole("button", { name: "Revoke document" }));
    expect(await screen.findByText(/PDF deadlines are unavailable/)).toBeInTheDocument();
    expect(screen.queryByText("Legal hold")).not.toBeInTheDocument();
    expect(screen.queryByText(/Cleanup due/)).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Retention days")).not.toBeInTheDocument();
  });

  it("hides the old document status and the withdrawn policy itself", async () => {
    revoke(["/policies", "/policies/manage"]);
    expect(await screen.findByRole("link", { name: pdf.title })).toBeInTheDocument();
    await userEvent.click(await screen.findByRole("button", { name: "Revoke" }));
    await userEvent.click(screen.getByRole("button", { name: "Revoke document" }));
    expect(await screen.findByText(/Could not load uploaded documents/)).toBeInTheDocument();
    expect(await screen.findByRole("button", { name: "Try again" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: pdf.title })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Revoke" })).not.toBeInTheDocument();
  });
});

it("keeps the question open and busy while revoking, then puts the answer beside the document", async () => {
  let answer!: () => void;
  const { user } = setupReview();
  vi.spyOn(api, "revokePolicy").mockReturnValue(new Promise((r) => (answer = () => r({} as never))));
  await user.click(await screen.findByRole("button", { name: "Revoke" }));
  await user.click(screen.getByRole("button", { name: "Revoke document" }));
  const panel = screen.getByRole("alertdialog");
  expect(panel).toHaveAttribute("aria-busy", "true");
  expect(panel).toHaveTextContent("Sending…");
  expect(panel).toHaveFocus();
  answer();
  const words = await screen.findByText("Returns SOP has been revoked.");
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(document.activeElement).not.toBe(document.body);
  expect(words.closest(".card-chai")).toHaveTextContent("Returns SOP");
});

it("asks before it revokes, and Cancel sends nothing", async () => {
  const { user, calls } = setupReview();
  await user.click(await screen.findByRole("button", { name: "Revoke" }));
  expect(screen.getByRole("alertdialog", { name: "Revoke Returns SOP?" })).toBeInTheDocument();
  expect(screen.getByText(/can't be undone/)).toBeInTheDocument();
  await user.click(screen.getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("alertdialog")).toBeNull();
  expect(calls.some((call) => call.path.endsWith("/revoke"))).toBe(false);
});
