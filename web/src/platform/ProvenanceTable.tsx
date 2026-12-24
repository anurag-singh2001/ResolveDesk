import { useEffect, useState } from "react";
import { ErrorState, Field, EmptyState, Loading, cx, inputClass, numClass, tableClass, tableWrapClass, tdClass, thClass } from "../components/ui";
import { useApi } from "../lib/useApi";
import { LoadMore, usePaged } from "./EvalRuns";
import { microToRupees } from "./parts";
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
  const right = cx(tdClass, numClass, "text-right");
  const page = paged.first;

  if (paged.loading) return <Loading label="Loading cost and timing…" />;
  if (paged.error) return <ErrorState error={paged.error} onRetry={paged.reload} />;
  if (!page) return null;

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
      {paged.items.length === 0 ? (
        <EmptyState title="No model calls recorded">Nothing has been recorded for this business yet.</EmptyState>
      ) : (
        <div className={tableWrapClass}>
          <table className={tableClass}>
            <thead>
              <tr>
                <th className={thClass}>Day</th>
                <th className={thClass}>Provider</th>
                <th className={thClass}>Model</th>
                {["Calls", "Failed", "Tokens in", "Tokens out", "Cost", "Average time"].map((h) => (
                  <th key={h} className={cx(thClass, "text-right")}>{h}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {paged.items.map((r, i) => (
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
            </tbody>
          </table>
        </div>
      )}
      <LoadMore paged={paged} label="Load more cost and timing rows" />
    </>
  );
}

export function ProvenanceTable() {
  const { get } = usePlatform();
  const tenants = useApi(() => get<TenantRow[]>("/tenants"), [get]);
  const [tenant, setTenant] = useState<string>("");

  useEffect(() => {
    if (!tenant && tenants.data && tenants.data.length > 0) setTenant(tenants.data[0].tenant_slug);
  }, [tenant, tenants.data]);

  if (tenants.loading) return <Loading label="Loading businesses…" />;
  if (tenants.error) return <ErrorState error={tenants.error} onRetry={() => void tenants.reload()} />;
  if (!tenants.data || tenants.data.length === 0) return <EmptyState title="No businesses yet" />;

  return (
    <>
      <div className="mb-3 max-w-xs">
        <Field label="Business" htmlFor="provenance-tenant">
          <select id="provenance-tenant" className={inputClass} value={tenant} onChange={(e) => setTenant(e.target.value)}>
            {tenants.data.map((t) => (
              <option key={t.tenant_slug} value={t.tenant_slug}>{t.tenant_slug}</option>
            ))}
          </select>
        </Field>
      </div>
      {tenant && <Rows key={tenant} tenant={tenant} />}
    </>
  );
}
