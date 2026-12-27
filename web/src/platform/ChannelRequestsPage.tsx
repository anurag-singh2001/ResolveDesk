import { Section as Loaded, SkeletonRows } from "../components/states";
import { EmptyState, cx, tdClass } from "../components/ui";
import { formatDateTime, humanize } from "../lib/format";
import { DataTable, PortalHeader, Th, useRead } from "./parts";
import { usePlatform } from "./session";
import type { ChannelRequestRow } from "./types";

export function ChannelRequestsPage() {
  const { get } = usePlatform();
  const requests = useRead(() => get<ChannelRequestRow[]>("/channel-requests"), [get]);
  return (
    <>
      <PortalHeader
        title="Channel requests"
        subtitle={'"We use this" requests from business owners, newest first. Saved only; nothing was sent to the channel or the business.'}
      />
      <Loaded
        state={requests}
        what="the channel requests"
        skeleton={<div className="pt-6"><SkeletonRows rows={4} rowClassName="h-20" label="Loading channel requests…" /></div>}
        empty={<EmptyState level={2} title="No channel requests yet">When an HQ owner asks for a channel, it shows here.</EmptyState>}
      >
        {(rows) => (
          <DataTable
            caption="Channel requests"
            head={
              <>
                <Th>Business</Th>
                <Th>Channel</Th>
                <Th>Contact</Th>
                <Th>Requested</Th>
              </>
            }
          >
            {rows.map((r, i) => (
              <tr key={`${r.tenant_slug}-${r.channel_key}-${r.requested_at}-${i}`}>
                <td className={tdClass}>{r.tenant_name}</td>
                <td className={tdClass}>{humanize(r.channel_key)}</td>
                <td className={cx(tdClass, "break-words")}>
                  <div>{r.contact_name}</div>
                  {r.contact_email && <div className="text-muted-foreground">{r.contact_email}</div>}
                  {r.contact_phone && <div className="text-muted-foreground">{r.contact_phone}</div>}
                </td>
                <td className={cx(tdClass, "whitespace-nowrap")}>{formatDateTime(r.requested_at)}</td>
              </tr>
            ))}
          </DataTable>
        )}
      </Loaded>
    </>
  );
}
