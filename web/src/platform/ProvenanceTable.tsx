import { Section as Loaded, Skeleton, SkeletonGroup, SkeletonRows } from "../components/states";
import { EmptyState, Field, cx, inputClass, numClass, tdClass } from "../components/ui";
import { useFilters } from "../lib/useFilters";
import { LoadMore, usePaged } from "./EvalRuns";
import type { Paged } from "./EvalRuns";
import { DataTable, Th, microToRupees, useRead } from "./parts";
import { usePlatform } from "./session";
import type { ProvenanceItem, ProvenancePage } from "./evalTypes";
import type { TenantRow } from "./types";

const PAGE_SIZE = 20;

function Rows({ tenant }: { tenant: string }) {
  const { get } = usePlatform();
  const paged = usePaged<ProvenancePage, ProvenanceItem>(
    (cursor) =>
      get<ProvenancePage>(
        `/ai-provenance?tenant=${encodeURIComponent(tenant)}&limit=${PAGE_SIZE}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ""}`,
      ),
    [get, tenant],
  );
  return (
    <Loaded
      state={paged}
      skeleton={<div className="pt-6"><SkeletonRows rows={5} rowClassName="h-16" label="Loading cost and timing…" /></div>}
    >
      {() => <CostTable paged={paged} />}
    </Loaded>
  );
}

function CostTable({ paged }: { paged: Paged<ProvenancePage, ProvenanceItem> }) {
  const right = cx(tdClass, numClass, "text-right");
  if (!paged.data) return null;
  const { first: page, items } = paged.data;
  return (
    <>
      <p className="mb-3 text-sm text-muted-foreground">
        Cost: {page.price_table.label}
        {page.price_table.version ? (
          <>, version <span className="font-mono">{page.price_table.version.slice(0, 12)}</span></>
        ) : (
          ", version Unknown"
        )}
        . Price history is not versioned, so older rows use today's prices. Tokens and times are measured.
      </p>
      {items.length === 0 ? (
        <EmptyState title="No model calls recorded">Nothing has been recorded for this business yet.</EmptyState>
      ) : (
        <DataTable
          caption="Cost and timing by day, provider and model"
          head={
            <>
              <Th>Day</Th>
              <Th>Provider</Th>
              <Th>Model</Th>
              {["Calls", "Failed", "Tokens in", "Tokens out", "Cost", "Average time"].map((h) => (
                <Th key={h} right>{h}</Th>
              ))}
            </>
          }
        >
              {items.map((r, i) => (
                <tr key={`${r.day}|${r.provider}|${r.model}|${i}`}>
                  <td className={cx(tdClass, "font-mono whitespace-nowrap")}>{r.day}</td>
                  <td className={tdClass}>{r.provider}</td>
                  <td className={cx(tdClass, "font-mono")}>{r.model}</td>
                  <td className={right}>{r.call_count}</td>
                  <td className={right}>{r.failure_count}</td>
                  <td className={right}>{r.tokens_in}</td>
                  <td className={right}>{r.tokens_out}</td>
                  <td className={cx(tdClass, "text-right")}>
                    {r.cost.state === "estimated" && r.cost.micro_paise !== null ? (
                      <>
                        <div className={numClass}>{microToRupees(r.cost.micro_paise)}</div>
                        <div className="text-xs text-muted-foreground">Estimated</div>
                      </>
                    ) : (
                      <>
                        <div className="italic text-muted-foreground">Unknown</div>
                        <div className="text-xs text-muted-foreground">Not in price table</div>
                      </>
                    )}
                  </td>
                  <td className={cx(tdClass, "text-right")}>
                    {r.latency.state === "measured" && r.latency.avg_ms !== null ? (
                      <>
                        <div className={numClass}>{r.latency.avg_ms} ms</div>
                        <div className="text-xs text-muted-foreground">Measured over {r.latency.call_count} calls</div>
                      </>
                    ) : (
                      <>
                        <div className="text-muted-foreground">N/A</div>
                        <div className="text-xs text-muted-foreground">No successful calls</div>
                      </>
                    )}
                  </td>
                </tr>
              ))}
        </DataTable>
      )}
      <LoadMore paged={paged} label="Load more cost and timing rows" />
    </>
  );
}

export function ProvenanceTable() {
  const { get } = usePlatform();
  const tenants = useRead(() => get<TenantRow[]>("/tenants"), [get]);
  const slugs = tenants.data?.map((t) => t.tenant_slug);
  const { values, set } = useFilters({ business: "" }, { business: slugs });

  return (
    <Loaded
      state={tenants}
      what="the businesses"
      skeleton={
        <SkeletonGroup label="Loading businesses…" className="space-y-3 pt-6">
          <Skeleton className="mb-3 h-16 max-w-xs" />
          <SkeletonRows rows={5} rowClassName="h-16" />
        </SkeletonGroup>
      }
      empty={<EmptyState title="No businesses yet">Nothing is set up on this platform.</EmptyState>}
    >
      {(rows) => {
        const tenant = values.business || rows[0].tenant_slug;
        return (
          <>
            <div className="mb-3 max-w-xs">
              <Field label="Business" htmlFor="provenance-tenant">
                <select id="provenance-tenant" className={inputClass} value={tenant} onChange={(e) => set({ business: e.target.value })}>
                  {rows.map((t) => (
                    <option key={t.tenant_slug} value={t.tenant_slug}>{t.tenant_slug}</option>
                  ))}
                </select>
              </Field>
            </div>
            <Rows key={tenant} tenant={tenant} />
          </>
        );
      }}
    </Loaded>
  );
}
