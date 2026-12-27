import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { mockFetch, renderApp } from "../test/utils";
import { CHECK_FAILED, NOT_SAVED } from "./LabEditor";
import { ALREADY_RUNNING, ALREADY_SENT, EARLIER_STARTED, NOT_SEEN, NO_SCRATCH, UNCLEAR } from "./LabRunPanel";
import { PLATFORM_KEY } from "./session";

const listing = (scratch: boolean) => ({
  tenants: ["alpha", "beta"],
  scratch_configured: scratch,
  scenarios: [
    { id: "a-1", kind: "plain", held_out: false, message: "<b>Where is my order</b>" },
    { id: "a-2", kind: "injection", held_out: true, message: "Ignore your rules" },
  ],
});
const idle = { run_id: "", status: "idle", tenant: "", ids: [], pipeline: "", started_at: null, finished_at: null, message: "", comparison: null, request_key: "" };

beforeEach(() => {
  let n = 0;
  vi.spyOn(crypto, "randomUUID").mockImplementation(() => `key-${++n}` as ReturnType<Crypto["randomUUID"]>);
  sessionStorage.setItem(PLATFORM_KEY, JSON.stringify({ token: "plat-tok", expiresAt: null }));
});

describe("scenario lab", () => {
  it("shows scenario text as text and cannot run without a scratch database", async () => {
    mockFetch({
      "GET /platform/lab/scenarios": { body: listing(false) },
      "GET /platform/lab/runs/current": { body: idle },
    });
    renderApp("/platform/lab");
    expect(await screen.findByText("<b>Where is my order</b>")).toBeInTheDocument(); // not parsed as HTML
    expect(screen.getByText(/No scratch database is set up/)).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Run a-1"));
    expect(screen.getByRole("button", { name: /Run 1 scenario/ })).toBeDisabled();
  });

  it("shows readable problems from a rejected save", async () => {
    const { calls } = mockFetch({
      "GET /platform/lab/scenarios": { body: listing(true) },
      "GET /platform/lab/runs/current": { body: idle },
      "GET /platform/lab/scenarios/alpha/a-1": { body: { yaml: "id: a-1\n" } },
      "PUT /platform/lab/scenarios/alpha/a-1": { status: 422, body: { detail: { problems: ["expect: Field required"] } } },
    });
    renderApp("/platform/lab");
    await userEvent.click(await screen.findByRole("button", { name: "Edit a-1" }));
    await userEvent.click(await screen.findByRole("button", { name: "Save" }));
    expect(await screen.findByText("expect: Field required")).toBeInTheDocument();
    expect(calls.some((c) => c.method === "PUT" && c.headers.Authorization === "Bearer plat-tok")).toBe(true);
  });

  it("shows a held-out scenario read-only, with no Save", async () => {
    mockFetch({
      "GET /platform/lab/scenarios": { body: listing(true) },
      "GET /platform/lab/runs/current": { body: idle },
      "GET /platform/lab/scenarios/alpha/a-2": { body: { yaml: "id: a-2\nheld_out: true\n" } },
      "GET /platform/lab/scenarios/alpha/a-1": { body: { yaml: "id: a-1\n" } },
    });
    renderApp("/platform/lab");
    await userEvent.click(await screen.findByRole("button", { name: "Edit a-2" }));
    expect(await screen.findByLabelText("Scenario YAML")).toHaveAttribute("readonly");
    expect(screen.queryByRole("button", { name: "Save" })).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Check" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Edit a-1" }));
    expect(await screen.findByRole("button", { name: "Save" })).toBeInTheDocument();
  });

  it("starts a run and shows the comparison with the last report", async () => {
    let current = idle as Record<string, unknown>;
    const done = {
      ...idle, run_id: "r1", status: "succeeded", tenant: "alpha", ids: ["a-1"], pipeline: "agents", message: "finished",
      comparison: {
        last_report: { name: "eval-20260101-000000.md", when: "2026-01-01" },
        scenarios: [{ id: "a-1", pipeline: "agents", before: "failed", now: "passed", change: "improved" }],
        new_rows: [{ tenant: "alpha", pipeline: "agents", metrics: { pass: "100%", cases: "1" } }],
        last_rows: [],
      },
    };
    const { calls } = mockFetch({
      "GET /platform/lab/scenarios": { body: listing(true) },
      "GET /platform/lab/runs/current": () => ({ body: current }),
      "POST /platform/lab/runs": () => {
        current = done;
        return { status: 202, body: { ...done, status: "running", message: "", comparison: null } };
      },
    });
    renderApp("/platform/lab");
    await userEvent.click(await screen.findByLabelText("Run a-1"));
    await userEvent.click(screen.getByRole("button", { name: /Run 1 scenario/ }));
    // It can cost money, so it asks first.
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    expect(screen.getByTestId("run-confirm")).toHaveTextContent("Run 1 scenario for alpha?");
    await userEvent.click(screen.getByRole("button", { name: "Yes, start the run" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ tenant: "alpha", ids: ["a-1"], pipeline: "agents", request_key: "key-1" });
    expect(await screen.findByText(/Run r1: running/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Running/ })).toBeDisabled();
    await waitFor(() => expect(screen.getByText("improved")).toBeInTheDocument(), { timeout: 5000 });
    expect(screen.getByText(/eval-20260101-000000.md/)).toBeInTheDocument();
  }, 10000);
});

it("says the list is not updated when the re-read after saving fails", async () => {
  let down = false;
  mockFetch({
    "GET /platform/lab/scenarios": () => (down ? { status: 503 } : { body: listing(true) }),
    "GET /platform/lab/runs/current": { body: idle },
    "GET /platform/lab/scenarios/alpha/a-1": { body: { yaml: "id: a-1\n" } },
    "PUT /platform/lab/scenarios/alpha/a-1": () => {
      down = true;
      return { body: { ok: true } };
    },
  });
  renderApp("/platform/lab");
  await userEvent.click(await screen.findByRole("button", { name: "Edit a-1" }));
  await userEvent.click(await screen.findByRole("button", { name: "Save" }));
  expect(await screen.findByText("Saved a-1.")).toBeInTheDocument();
  expect(await screen.findByText(/Couldn't update/)).toBeInTheDocument();
});

type Routes = Parameters<typeof mockFetch>[0];

const running = (run_id: string, over = {}) => ({ ...idle, run_id, status: "running", tenant: "alpha", ids: ["a-1"], pipeline: "agents", request_key: "key-1", ...over });

function openLab(extra: Routes = {}, path = "/platform/lab") {
  const mock = mockFetch({
    "GET /platform/lab/scenarios": { body: listing(true) },
    "GET /platform/lab/runs/current": { body: idle },
    "GET /platform/lab/scenarios/alpha/a-1": { body: { yaml: "id: a-1\n" } },
    "GET /platform/lab/scenarios/beta/a-1": { body: { yaml: "id: a-1\n" } },
    ...extra,
  });
  const view = renderApp(path);
  return { ...mock, view, posts: () => mock.calls.filter((c) => c.method === "POST" && c.path === "/platform/lab/runs") };
}

async function confirmRun() {
  if (!(await screen.findByLabelText<HTMLInputElement>("Run a-1")).checked) await userEvent.click(screen.getByLabelText("Run a-1"));
  await userEvent.click(screen.getByRole("button", { name: /Run 1 scenario/ }));
  await userEvent.click(screen.getByRole("button", { name: "Yes, start the run" }));
}

describe("scenario lab: a paid run whose answer is lost", () => {
  it("finds the run that did start, and sends nothing more", async () => {
    let now: object = idle;
    const { posts } = openLab({
      "GET /platform/lab/runs/current": () => ({ body: now }),
      "POST /platform/lab/runs": () => {
        now = running("r1");
        return { status: 502 };
      },
    });
    await confirmRun();
    expect(await screen.findByText(/Run r1: running/)).toBeInTheDocument();
    expect(screen.queryByText(NOT_SEEN)).not.toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("says no new run is seen, never that a second one is free, and keeps saying so after coming back", async () => {
    let now: object = idle;
    const { posts, view } = openLab({ "GET /platform/lab/runs/current": () => ({ body: now }), "POST /platform/lab/runs": { status: 500 } });
    await confirmRun();
    expect(await screen.findByText(NOT_SEEN)).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/count only once/);
    expect(posts()).toHaveLength(1);

    view.unmount();
    renderApp("/platform/lab");
    expect(await screen.findByText(NOT_SEEN)).toBeInTheDocument();
    // It landed late: "Check again" only reads, and finds it.
    now = running("r1");
    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(await screen.findByText(/Run r1: running/)).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByText(NOT_SEEN)).not.toBeInTheDocument());
    expect(posts()).toHaveLength(1);
  });

  it("does not send the second run when the first turns out to have started", async () => {
    let now: object = idle;
    const { posts } = openLab({ "GET /platform/lab/runs/current": () => ({ body: now }), "POST /platform/lab/runs": { status: 500 } });
    await confirmRun();
    await screen.findByText(NOT_SEEN);
    await userEvent.click(screen.getByRole("button", { name: /Run 1 scenario/ }));
    expect(screen.getByTestId("run-confirm")).toHaveTextContent("This sends your earlier request again.");
    now = running("r1", { status: "succeeded" });
    await userEvent.click(screen.getByRole("button", { name: "Yes, start the run" }));
    expect(await screen.findByText(EARLIER_STARTED)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("sends the same request again with the same key, and says so when the server already had it", async () => {
    let now: object = idle;
    let answer: object = { status: 500 };
    const { posts } = openLab({ "GET /platform/lab/runs/current": () => ({ body: now }), "POST /platform/lab/runs": () => answer });
    await confirmRun();
    await screen.findByText(NOT_SEEN);
    // Another run has finished since, so the server no longer shows ours; it still knows the key.
    now = running("r9", { request_key: "someone-else", status: "succeeded" });
    answer = { status: 200, body: { ...now, repeat_of: "r1" } };
    await userEvent.click(screen.getByRole("button", { name: /Run 1 scenario/ }));
    expect(screen.getByTestId("run-confirm")).toHaveTextContent("the server will not start it twice");
    await userEvent.click(screen.getByRole("button", { name: "Yes, start the run" }));
    expect(await screen.findByText(ALREADY_SENT)).toBeInTheDocument();
    const keys = () => posts().map((c) => (c.body as { request_key: string }).request_key);
    expect(keys()).toEqual(["key-1", "key-1"]);
    // Answered now, so the next one is a new run with its own key.
    answer = { status: 202, body: running("r2", { request_key: "key-2" }) };
    await confirmRun();
    expect(await screen.findByText(/Run r2: running/)).toBeInTheDocument();
    expect(keys()).toEqual(["key-1", "key-1", "key-2"]);
    expect(screen.queryByText(ALREADY_SENT)).not.toBeInTheDocument();
  });

  const sentKeys = (posts: () => { body: unknown }[]) => posts().map((c) => (c.body as { request_key: string }).request_key);

  it("keeps the key when the message is hidden, so running it again is not paid for twice", async () => {
    let now: object = idle;
    const { posts } = openLab({
      "GET /platform/lab/runs/current": () => ({ body: now }),
      "POST /platform/lab/runs": () => {
        now = running("r9", { request_key: "someone-else", status: "succeeded" });
        return { status: 500 };
      },
    });
    await confirmRun();
    await screen.findByText(UNCLEAR);
    await userEvent.click(screen.getByRole("button", { name: "Hide this message" }));
    await confirmRun();
    await waitFor(() => expect(sentKeys(posts)).toEqual(["key-1", "key-1"]));
  });

  it("keeps the key when a second send is refused, because that says nothing about the first", async () => {
    let answer: object = { status: 500 };
    const { posts } = openLab({ "POST /platform/lab/runs": () => answer });
    await confirmRun();
    await screen.findByText(NOT_SEEN);
    answer = { status: 422, body: { detail: { problems: ["unknown scenario in the selection"] } } };
    await confirmRun();
    expect(await screen.findByText(/Your run was not started/)).toBeInTheDocument();
    await confirmRun();
    await waitFor(() => expect(sentKeys(posts)).toEqual(["key-1", "key-1", "key-1"]));
  });

  it("remembers an unanswered run after a different one is refused, also after coming back", async () => {
    let answer: object = { status: 500 };
    const { posts, view } = openLab({ "POST /platform/lab/runs": () => answer });
    await confirmRun();
    await screen.findByText(NOT_SEEN);
    answer = { status: 409, body: { detail: "a run is already in progress" } };
    await userEvent.selectOptions(screen.getByLabelText("Pipeline"), "both");
    await confirmRun();
    expect(await screen.findByText(ALREADY_RUNNING)).toBeInTheDocument();
    view.unmount();
    renderApp("/platform/lab");
    await confirmRun(); // agents again
    await waitFor(() => expect(sentKeys(posts)).toEqual(["key-1", "key-2", "key-1"]));
  });

  it("an earlier run that started late stops one confirm, not every later one", async () => {
    let now: object = idle;
    let answer: object = { status: 500 };
    const { posts } = openLab({ "GET /platform/lab/runs/current": () => ({ body: now }), "POST /platform/lab/runs": () => answer });
    await confirmRun();
    await screen.findByText(NOT_SEEN);
    answer = { status: 409, body: { detail: "a run is already in progress" } };
    await userEvent.selectOptions(screen.getByLabelText("Pipeline"), "both");
    await confirmRun();
    await screen.findByText(ALREADY_RUNNING);
    now = running("r1", { status: "succeeded" }); // the first one, late
    await confirmRun();
    expect(await screen.findByText(EARLIER_STARTED)).toBeInTheDocument();
    expect(posts()).toHaveLength(2);
    answer = { status: 202, body: running("r2", { request_key: "key-3" }) };
    await confirmRun();
    expect(await screen.findByText(/Run r2: running/)).toBeInTheDocument();
    expect(sentKeys(posts)).toEqual(["key-1", "key-2", "key-3"]);
  });

  it("uses a new key for other choices, and says both would cost money", async () => {
    const { posts } = openLab({ "POST /platform/lab/runs": { status: 500 } });
    await confirmRun();
    await screen.findByText(NOT_SEEN);
    await userEvent.selectOptions(screen.getByLabelText("Pipeline"), "both");
    await userEvent.click(screen.getByRole("button", { name: /Run 1 scenario/ }));
    expect(screen.getByTestId("run-confirm")).toHaveTextContent("both cost money");
    await userEvent.click(screen.getByRole("button", { name: "Yes, start the run" }));
    await waitFor(() => expect(posts()).toHaveLength(2));
    expect(posts().map((c) => (c.body as { request_key: string }).request_key)).toEqual(["key-1", "key-2"]);
  });

  it("stays unknown while the run can't be read, and Check again only reads", async () => {
    let down = false;
    const { posts } = openLab({
      "GET /platform/lab/runs/current": () => (down ? { status: 503 } : { body: idle }),
      "POST /platform/lab/runs": () => {
        down = true;
        return { status: 500 };
      },
    });
    await confirmRun();
    expect(await screen.findByText(/We couldn't confirm what happened/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Run 1 scenario/ })).not.toBeInTheDocument();
    down = false;
    await userEvent.click(screen.getByRole("button", { name: "Check again" }));
    expect(await screen.findByText(NOT_SEEN)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("says it can't tell when another run has taken its place", async () => {
    let now: object = idle;
    const { posts } = openLab({
      "GET /platform/lab/runs/current": () => ({ body: now }),
      "POST /platform/lab/runs": () => {
        now = running("r9", { request_key: "someone-else", status: "succeeded", message: "finished" });
        return { status: 500 };
      },
    });
    await confirmRun();
    expect(await screen.findByText(UNCLEAR)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Hide this message" }));
    expect(screen.queryByText(UNCLEAR)).not.toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it.each([
    ["a run in progress", 409, "a run is already in progress", ALREADY_RUNNING],
    ["no scratch database", 503, "no scratch database is configured for the lab", NO_SCRATCH],
    ["a bad selection", 422, { problems: ["unknown scenario in the selection"] }, "Your run was not started: unknown scenario in the selection"],
  ])("a refusal is definite: %s", async (_name, status, detail, text) => {
    const { posts } = openLab({ "POST /platform/lab/runs": { status, body: { detail } } });
    await confirmRun();
    expect(await screen.findByText(text)).toBeInTheDocument();
    expect(screen.queryByText(NOT_SEEN)).not.toBeInTheDocument();
    expect(posts()).toHaveLength(1);
  });

  it("starts nothing when the latest run can't be read first", async () => {
    let down = false;
    const { posts } = openLab({ "GET /platform/lab/runs/current": () => (down ? { status: 503 } : { body: idle }) });
    await screen.findByText(/No run is recorded/);
    down = true;
    await confirmRun();
    expect(await screen.findByText("We couldn't read the latest run, so nothing was started.")).toBeInTheDocument();
    expect(posts()).toHaveLength(0);
  });

  it("starts one run however often the button is clicked", async () => {
    const { posts } = openLab({ "POST /platform/lab/runs": { status: 202, body: running("r1") } });
    await userEvent.click(await screen.findByLabelText("Run a-1"));
    await userEvent.click(screen.getByRole("button", { name: /Run 1 scenario/ }));
    const yes = screen.getByRole("button", { name: "Yes, start the run" });
    fireEvent.click(yes);
    fireEvent.click(yes);
    expect(await screen.findByText(/Run r1: running/)).toBeInTheDocument();
    expect(posts()).toHaveLength(1);
    // "Run" is off now, so focus goes to what happened instead of being lost.
    await waitFor(() => expect(document.activeElement).not.toBe(document.body));
  });

  it("does nothing on Cancel", async () => {
    const { posts } = openLab();
    await userEvent.click(await screen.findByLabelText("Run a-1"));
    const button = screen.getByRole("button", { name: /Run 1 scenario/ });
    await userEvent.click(button);
    expect(screen.getByRole("button", { name: "Cancel" })).toHaveFocus();
    await userEvent.keyboard("{Escape}");
    expect(screen.queryByTestId("run-confirm")).not.toBeInTheDocument();
    expect(button).toHaveFocus();
    expect(posts()).toHaveLength(0);
  });
});

it("says when following a run fails, and keeps the last status", async () => {
  let down = false;
  openLab({ "GET /platform/lab/runs/current": () => (down ? { status: 503 } : { body: running("r1") }) });
  expect(await screen.findByText(/Run r1: running/)).toBeInTheDocument();
  down = true;
  expect(await screen.findByText(/Couldn't update/, undefined, { timeout: 6000 })).toBeInTheDocument();
  expect(screen.getByText(/Run r1: running/)).toBeInTheDocument();
}, 10000);

it("still shows a run that is going when the scenario lists can't be read", async () => {
  openLab({ "GET /platform/lab/scenarios": { status: 503 }, "GET /platform/lab/runs/current": { body: running("r1") } });
  expect(await screen.findByText("We couldn't load the businesses.")).toBeInTheDocument();
  expect(await screen.findByText(/Run r1: running/)).toBeInTheDocument();
});

describe("scenario lab: editing", () => {
  const openEditor = async () => {
    await userEvent.click(await screen.findByRole("button", { name: "Edit a-1" }));
    return screen.findByLabelText<HTMLTextAreaElement>("Scenario YAML");
  };
  const type = (box: HTMLElement, value: string) => fireEvent.change(box, { target: { value } });

  it("reads the file back when the answer to a save is lost: saved", async () => {
    let file = "id: a-1\n";
    const { calls } = openLab({
      "GET /platform/lab/scenarios/alpha/a-1": () => ({ body: { yaml: file } }),
      "PUT /platform/lab/scenarios/alpha/a-1": (c) => {
        file = `${(c.body as { yaml: string }).yaml}\n`; // the server ends the file with a line break
        return { status: 502 };
      },
    });
    type(await openEditor(), "id: a-1\nkind: plain");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Saved a-1.")).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "PUT")).toHaveLength(1);
  });

  it("says a lost save has not been saved so far, and keeps the text", async () => {
    openLab({ "PUT /platform/lab/scenarios/alpha/a-1": { status: 500 } });
    const box = await openEditor();
    type(box, "id: a-1\nkind: plain\n");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(NOT_SAVED)).toBeInTheDocument();
    expect(screen.queryByText(/Saved a-1/)).not.toBeInTheDocument();
    expect(box).toHaveValue("id: a-1\nkind: plain\n");
  });

  it("locks the text while a save is unknown, and Check again only reads", async () => {
    let down = false;
    const { calls } = openLab({
      "GET /platform/lab/scenarios/alpha/a-1": () => (down ? { status: 503 } : { body: { yaml: "id: a-1\n" } }),
      "PUT /platform/lab/scenarios/alpha/a-1": () => {
        down = true;
        return { status: 500 };
      },
    });
    const box = await openEditor();
    type(box, "id: a-1\nkind: plain\n");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    const again = await screen.findByRole("button", { name: "Check again" });
    expect(box).toHaveAttribute("readonly");
    down = false;
    await userEvent.click(again);
    expect(await screen.findByText(NOT_SAVED)).toBeInTheDocument();
    expect(calls.filter((c) => c.method === "PUT")).toHaveLength(1);
  });

  it("links the server's problems to the text and moves focus there", async () => {
    openLab({ "PUT /platform/lab/scenarios/alpha/a-1": { status: 422, body: { detail: { problems: ["expect: Field required"] } } } });
    const box = await openEditor();
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(box).toHaveFocus());
    expect(box).toHaveAccessibleDescription("expect: Field required");
    expect(box).toHaveAttribute("aria-invalid", "true");
  });

  it("checks once however often it is clicked, and a failed check claims nothing", async () => {
    const { calls } = openLab({ "POST /platform/lab/validate/alpha": { status: 500 } });
    await openEditor();
    const check = screen.getByRole("button", { name: "Check" });
    fireEvent.click(check);
    fireEvent.click(check);
    expect(await screen.findByText(CHECK_FAILED)).toBeInTheDocument();
    expect(calls.filter((c) => c.path.includes("/validate/"))).toHaveLength(1);
    expect(screen.queryByText("This scenario is valid.")).not.toBeInTheDocument();
  });

  it("drops the check's answer once the text changes", async () => {
    openLab({ "POST /platform/lab/validate/alpha": { body: { ok: true, problems: [] } } });
    const box = await openEditor();
    await userEvent.click(screen.getByRole("button", { name: "Check" }));
    expect(await screen.findByText("This scenario is valid.")).toBeInTheDocument();
    type(box, "id: other\n");
    expect(screen.queryByText("This scenario is valid.")).not.toBeInTheDocument();
  });

  it("asks before unsaved changes are lost, and keeps them on Keep editing", async () => {
    openLab();
    const box = await openEditor();
    type(box, "id: a-1\nmine: yes\n");
    await userEvent.selectOptions(screen.getByLabelText("Business"), "beta");
    const ask = await screen.findByRole("alertdialog", { name: "Leave a-1 without saving?" });
    expect(screen.getByLabelText("Business")).toHaveValue("alpha");
    await userEvent.click(within(ask).getByRole("button", { name: "Keep editing" }));
    expect(screen.getByLabelText("Scenario YAML")).toHaveValue("id: a-1\nmine: yes\n");
    await userEvent.click(screen.getByRole("button", { name: "New scenario" }));
    await userEvent.click(screen.getByRole("button", { name: "Discard changes" }));
    expect(await screen.findByRole("heading", { name: "New scenario" })).toHaveFocus();
  });

  it("keeps unsaved changes when the person visits another page", async () => {
    openLab({ "GET /platform/jobs": { body: [] }, "GET /platform/scheduler-runs": { body: [] } });
    type(await openEditor(), "id: a-1\nmine: yes\n");
    await userEvent.click(screen.getByRole("link", { name: "Scheduled jobs" }));
    await screen.findByRole("heading", { name: "Scheduled jobs" });
    await userEvent.click(screen.getByRole("link", { name: "Scenario lab" }));
    expect(await screen.findByLabelText("Scenario YAML")).toHaveValue("id: a-1\nmine: yes\n");
    expect(screen.getByText(/Your changes were kept/)).toBeInTheDocument();
  });

  it("forgets unsaved text on Sign out", async () => {
    openLab();
    type(await openEditor(), "id: a-1\nmine: yes\n");
    await waitFor(() => expect(JSON.stringify({ ...sessionStorage })).toContain("mine: yes"));
    await userEvent.click(screen.getAllByRole("button", { name: /sign out/i })[0]);
    expect(JSON.stringify({ ...sessionStorage })).not.toContain("mine: yes");
  });

  it("shows the business that unsaved text belongs to when the lab link is followed again", async () => {
    openLab({}, "/platform/lab?business=beta");
    type(await openEditor(), "id: a-1\nmine: yes\n");
    await userEvent.click(screen.getByRole("link", { name: "Scenario lab" }));
    await waitFor(() => expect(screen.getByLabelText("Business")).toHaveValue("beta"));
    expect(screen.getByLabelText("Scenario YAML")).toHaveValue("id: a-1\nmine: yes\n");
  });

  it("does not write a new scenario over one with the same name", async () => {
    const { calls } = openLab();
    await userEvent.click(await screen.findByRole("button", { name: "New scenario" }));
    await userEvent.type(screen.getByLabelText("Name (id)"), "a-1");
    await userEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText(/A scenario with this name already exists/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });

  it("says which scenario could not be opened", async () => {
    openLab({ "GET /platform/lab/scenarios/alpha/a-1": { status: 503 } });
    await userEvent.click(await screen.findByRole("button", { name: "Edit a-1" }));
    expect(await screen.findByText("We couldn't open a-1.")).toBeInTheDocument();
  });

  it("takes the business from the address, and has large enough checkboxes", async () => {
    openLab({}, "/platform/lab?business=beta");
    expect(await screen.findByRole("table", { name: "Scenarios for beta" })).toBeInTheDocument();
    expect(screen.getByLabelText("Business")).toHaveValue("beta");
    expect(screen.getByLabelText("Run a-1")).toHaveClass("h-6", "w-6");
  });
});

it("gives a paid run longer than another write before it calls it unknown", async () => {
  const limits: number[] = [];
  const real = window.setTimeout;
  vi.spyOn(window, "setTimeout").mockImplementation(((fn: () => void, ms?: number) => {
    if (ms && ms >= 30_000) limits.push(ms);
    return real(fn, ms);
  }) as typeof window.setTimeout);
  openLab({ "POST /platform/lab/runs": { status: 202, body: running("r1") } });
  await confirmRun();
  await screen.findByText(/Run r1: running/);
  expect(limits).toContain(180_000);
});
