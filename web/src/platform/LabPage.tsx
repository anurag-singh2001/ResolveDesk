import { useEffect, useRef, useState } from "react";
import { ConfirmPanel } from "../components/ConfirmPanel";
import { Section as Loaded, Skeleton, SkeletonGroup, SkeletonRows } from "../components/states";
import { Button, EmptyState, ErrorState, Field, PageHeader, inputClass, tdClass } from "../components/ui";
import { useApi } from "../lib/useApi";
import type { AsyncState } from "../lib/useApi";
import { useFilters } from "../lib/useFilters";
import { LabEditor } from "./LabEditor";
import { LabRunPanel } from "./LabRunPanel";
import { readDraft, writeDraft } from "./labState";
import type { Draft } from "./labState";
import { DataTable, Section, Th } from "./parts";
import { usePlatform } from "./session";
import type { LabListing } from "./types";

const NEW_TEXT = `id: new-scenario-001
tenant: TENANT
kind: plain
message: Write the customer's message here.
order:
  select: latest
expect:
  category: null
  outcome: escalated
held_out: false
`;

interface Opened {
  draft: Draft;
  readOnly: boolean;
  restored: boolean;
  /** One per opening, so the editor starts afresh. */
  turn: number;
}

function restore(): Opened | null {
  const draft = readDraft();
  return draft && { draft, readOnly: false, restored: true, turn: 0 };
}

export function LabPage() {
  const { get } = usePlatform();
  // Without a business the server answers with the list of businesses.
  const base = useApi(() => get<LabListing>("/lab/scenarios?tenant="), [get]);
  const tenants = base.data?.tenants;
  const { values, set } = useFilters({ business: "" }, { business: tenants });
  const tenant = tenants ? values.business || tenants[0] || "" : "";
  const listing = useApi(
    () => (tenant ? get<LabListing>(`/lab/scenarios?tenant=${encodeURIComponent(tenant)}`) : Promise.reject(new Error("no business yet"))),
    [get, tenant],
  );
  const rows = listing.data?.scenarios ?? [];
  const [picked, setPicked] = useState<Set<string>>(new Set());
  const [opened, setOpened] = useState<Opened | null>(restore);
  /** The latest unsaved work, as the editor last reported it. */
  const draft = useRef<Draft | null>(opened?.draft ?? null);
  /** Something that would close the editor, waiting for an answer. */
  const [leaving, setLeaving] = useState<{ go: () => void } | null>(null);
  const page = useRef<HTMLDivElement>(null);

  const keepDraft = (next: Draft | null) => {
    draft.current = next;
    writeDraft(next);
  };
  const show = (next: Omit<Opened, "turn"> | null) => setOpened((was) => next && { ...next, turn: (was?.turn ?? 0) + 1 });

  /** Asks first when there are unsaved changes. */
  const leave = (go: () => void) => {
    if (draft.current) setLeaving({ go });
    else go();
  };

  // Leaving within the app keeps the draft; closing the tab would not.
  useEffect(() => {
    const warn = (e: BeforeUnloadEvent) => {
      if (draft.current) e.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);

  // Unsaved text belongs to its own business, so show that one, whatever link was followed.
  useEffect(() => {
    const kept = draft.current;
    if (!kept || kept.tenant === tenant || !tenants?.includes(kept.tenant)) return;
    set({ business: kept.tenant });
    // The editor closed with the change of business, so open it with the text as it was.
    setOpened((was) => ({ readOnly: false, ...was, draft: kept, restored: true, turn: (was?.turn ?? 0) + 1 }));
  }, [tenants, tenant, set]);

  function choose(next: string) {
    leave(() => {
      set({ business: next });
      setPicked(new Set());
      show(null);
    });
  }

  function toggle(id: string) {
    setPicked((p) => {
      const n = new Set(p);
      if (n.has(id)) n.delete(id);
      else n.add(id);
      return n;
    });
  }

  return (
    <div ref={page} tabIndex={-1}>
      <PageHeader title="Scenario lab" subtitle="Edit scenario files and run a few of them against a scratch database, never the demo data. Runs use the real models, one at a time." />
      <Loaded
        state={base}
        sign={false}
        what="the businesses"
        isEmpty={(d) => d.tenants.length === 0}
        empty={<EmptyState level={2} title="No businesses yet">Nothing is set up on this platform.</EmptyState>}
        skeleton={
          <SkeletonGroup label="Loading the scenario lab…" className="space-y-6">
            <Skeleton className="mb-6 h-16 max-w-xs" />
            <SkeletonRows rows={5} rowClassName="h-14" />
          </SkeletonGroup>
        }
      >
        {(d) => (
          <>
            <div className="mb-4 max-w-xs">
              <Field label="Business" htmlFor="lab-tenant">
                <select id="lab-tenant" className={inputClass} value={tenant} onChange={(e) => choose(e.target.value)}>
                  {d.tenants.map((t) => (<option key={t} value={t}>{t}</option>))}
                </select>
              </Field>
            </div>
            {leaving && (
              <div className="mb-4">
                <ConfirmPanel
                  title={`Leave ${draft.current?.id || "the new scenario"} without saving?`}
                  confirmLabel="Discard changes"
                  cancelLabel="Keep editing"
                  confirmVariant="danger"
                  returnFocusRef={page}
                  onCancel={() => setLeaving(null)}
                  onConfirm={() => {
                    keepDraft(null);
                    setLeaving(null);
                    leaving.go();
                  }}
                >
                  Changes that are not saved will be lost.
                </ConfirmPanel>
              </div>
            )}
            <Scenarios
              tenant={tenant}
              listing={listing}
              picked={picked}
              onToggle={toggle}
              opened={opened}
              leave={leave}
              show={show}
              onDraft={keepDraft}
            />
          </>
        )}
      </Loaded>
      {/* Also when the lists above can't be read: a run that is going still has to show. Only
          scenarios that are on the list now can be run. */}
      {!base.loading && (
        <LabRunPanel tenant={tenant} ids={rows.filter((s) => picked.has(s.id)).map((s) => s.id)} scratch={base.data?.scratch_configured} />
      )}
    </div>
  );
}

function Scenarios({ tenant, listing, picked, onToggle, opened, leave, show, onDraft }: {
  tenant: string;
  listing: AsyncState<LabListing>;
  picked: Set<string>;
  onToggle: (id: string) => void;
  opened: Opened | null;
  leave: (go: () => void) => void;
  show: (next: Omit<Opened, "turn"> | null) => void;
  onDraft: (draft: Draft | null) => void;
}) {
  const { get } = usePlatform();
  const rows = listing.data?.scenarios ?? [];
  const [opening, setOpening] = useState<string | null>(null);
  const [openError, setOpenError] = useState<{ id: string; error: unknown } | null>(null);
  const newButton = useRef<HTMLButtonElement>(null);
  // The business on screen; null once the page is gone. An answer for another one is dropped.
  const showing = useRef<string | null>(tenant);
  useEffect(() => {
    showing.current = tenant;
    setOpening(null);
    setOpenError(null);
    return () => {
      showing.current = null;
    };
  }, [tenant]);

  async function open(id: string) {
    if (opening) return;
    setOpenError(null);
    setOpening(id);
    try {
      const { yaml } = await get<{ yaml: string }>(`/lab/scenarios/${encodeURIComponent(tenant)}/${encodeURIComponent(id)}`);
      if (showing.current !== tenant) return;
      // Asked now, not on the click: the person may have typed in the open editor since.
      leave(() =>
        show({ draft: { tenant, id, name: id, text: yaml, saved: yaml }, readOnly: Boolean(rows.find((s) => s.id === id)?.held_out), restored: false }),
      );
    } catch (error) {
      if (showing.current === tenant) setOpenError({ id, error });
    } finally {
      if (showing.current === tenant) setOpening(null);
    }
  }

  function startNew() {
    const text = NEW_TEXT.replace("TENANT", tenant);
    show({ draft: { tenant, id: "", name: "", text, saved: text }, readOnly: false, restored: false });
  }

  return (
    <>
      <Section title="Scenarios">
        <Loaded
          state={listing}
          what="the scenarios"
          isEmpty={(d) => d.scenarios.length === 0}
          empty={<EmptyState title="No scenarios">This business has no scenario files yet.</EmptyState>}
          skeleton={<div className="pt-6"><SkeletonRows rows={5} rowClassName="h-14" label="Loading scenarios…" /></div>}
        >
          {(d) => (
            <DataTable
              caption={`Scenarios for ${tenant}`}
              head={
                <>
                  <Th>Run</Th>
                  <Th>Scenario</Th>
                  <Th>Kind</Th>
                  <Th>Message</Th>
                  <Th>Edit</Th>
                </>
              }
            >
              {d.scenarios.map((s) => (
                <tr key={s.id}>
                  <td className={tdClass}>
                    <input type="checkbox" className="h-6 w-6 accent-current" aria-label={`Run ${s.id}`} checked={picked.has(s.id)} onChange={() => onToggle(s.id)} />
                  </td>
                  <td className={tdClass}>{s.id}{s.held_out ? " (held out)" : ""}</td>
                  <td className={tdClass}>{s.kind}</td>
                  <td className={tdClass}>{s.message}</td>
                  <td className={tdClass}>
                    <Button
                      variant="outline"
                      loading={opening === s.id}
                      disabled={opening !== null}
                      onClick={() => void open(s.id)}
                      aria-label={`Edit ${s.id}`}
                    >
                      Edit
                    </Button>
                  </td>
                </tr>
              ))}
            </DataTable>
          )}
        </Loaded>
        {openError && (
          <div className="mt-3">
            <ErrorState title={`We couldn't open ${openError.id}.`} error={openError.error} onRetry={() => open(openError.id)} />
          </div>
        )}
        <div className="mt-3"><Button ref={newButton} variant="outline" disabled={!listing.data} onClick={() => leave(startNew)}>New scenario</Button></div>
      </Section>

      {opened && opened.draft.tenant === tenant && (
        <LabEditor
          key={opened.turn}
          open={opened.draft}
          readOnly={opened.readOnly}
          restored={opened.restored}
          taken={listing.data && listing.refreshError == null ? rows.map((s) => s.id) : null}
          onDraft={onDraft}
          onSaved={() => void listing.reload()}
          onClose={() =>
            leave(() => {
              show(null);
              newButton.current?.focus();
            })
          }
        />
      )}
    </>
  );
}
