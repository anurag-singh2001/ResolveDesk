import { EmptyState, ErrorState, Loading, PageHeader, cx, tableClass, tableWrapClass, tdClass, thClass } from "../components/ui";
import { formatDateTime, humanize } from "../lib/format";
import { useApi } from "../lib/useApi";
import { usePlatform } from "./session";
import type { ChannelRequestRow } from "./types";

export function ChannelRequestsPage() {
  const { get } = usePlatform();
  const { data, error, loading, reload } = useApi(() => get<ChannelRequestRow[]>("/channel-requests"), [get]);
  return (
    <>
      <PageHeader
        title="Channel requests"
        subtitle={'"We use this" requests from business owners, newest first. Saved only; nothing was sent to the channel or the business.'}
      />
      {loading && <Loading />}
      {!loading && error ? <ErrorState error={error} onRetry={() => void reload()} /> : null}
      {data && data.length === 0 && <EmptyState title="No channel requests yet">When an HQ owner asks for a channel, it shows here.</EmptyState>}
      {data && data.length > 0 && (
        <div className={tableWrapClass}>
          <table className={tableClass}>
            <caption className="sr-only">Channel requests</caption>
            <thead>
              <tr>
                <th scope="col" className={thClass}>Business</th>
                <th scope="col" className={thClass}>Channel</th>
                <th scope="col" className={thClass}>Contact</th>
                <th scope="col" className={thClass}>Note</th>
                <th scope="col" className={thClass}>Requested</th>
              </tr>
            </thead>
            <tbody>
              {data.map((r, i) => (
                <tr key={`${r.tenant_slug}-${r.channel_key}-${r.requested_at}-${i}`}>
                  <td className={tdClass}>{r.tenant_name}</td>
                  <td className={tdClass}>{humanize(r.channel_key)}</td>
                  <td className={cx(tdClass, "break-words")}>
                    <div>{r.contact_name}</div>
                    {r.contact_email && <div className="text-muted-foreground">{r.contact_email}</div>}
                    {r.contact_phone && <div className="text-muted-foreground">{r.contact_phone}</div>}
                  </td>
                  <td className={cx(tdClass, "max-w-xs break-words")}>{r.note || "n/a"}</td>
                  <td className={cx(tdClass, "whitespace-nowrap")}>{formatDateTime(r.requested_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
