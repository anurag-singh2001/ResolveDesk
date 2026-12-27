import { Link } from "react-router-dom";
import { api } from "../api/endpoints";
import type { Order } from "../api/types";
import { ChannelBadge, OrderStatusBadge } from "../components/badges";
import { OrderCaseUpdates, OrderUpdatesNotice } from "../components/OrderCaseUpdates";
import { useCustomerUpdates } from "../components/CustomerUpdates";
import { SkeletonCard, SkeletonGroup, Updating } from "../components/states";
import { Card, EmptyState, ErrorState, PageHeader } from "../components/ui";
import { formatDateTime } from "../lib/format";
import { formatPaise } from "../lib/money";
import { useApi } from "../lib/useApi";
import { useHeadingAfterRetry } from "../lib/usePageArrival";

export function placeLine(o: Pick<Order, "brand_name" | "location_name">): string {
  return [o.brand_name, o.location_name].filter(Boolean).join(" · ");
}

export function OrdersPage() {
  const { data, error, loading, refreshing, refreshError, reload } = useApi(() => api.orders(50), []);
  // Orders wait for the case updates drawn inside them, so no card grows after it is on screen.
  const { loading: updatesLoading } = useCustomerUpdates();
  useHeadingAfterRetry({ loading: loading || updatesLoading, error });

  return (
    <>
      <PageHeader title="My orders" subtitle="Pick an order to see what was delivered, or"
        highlight="report a problem in one step" />
      <OrderUpdatesNotice />
      {!error && data && <Updating active={refreshing} error={refreshError} onRetry={reload} />}
      {loading || (updatesLoading && !error) ? (
        <SkeletonGroup label="Loading your orders…" className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => (
            <SkeletonCard key={i} lines={2} className="h-36" />
          ))}
        </SkeletonGroup>
      ) : error ? (
        <ErrorState error={error} onRetry={reload} />
      ) : !data || data.length === 0 ? (
        <EmptyState level={2} title="No orders yet">When you place an order it will show up here.</EmptyState>
      ) : (
        <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {data.map((o) => (
            <li key={o.id} className="min-w-0">
              <Card className="flex h-full flex-col">
                <Link to={`/orders/${o.id}`} className="block flex-1 rounded-xl p-4">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="font-mono text-sm font-medium text-foreground">{o.external_ref}</div>
                      <div className="mt-0.5 truncate text-sm text-muted-foreground">{placeLine(o) || "Order"}</div>
                    </div>
                    <OrderStatusBadge status={o.status} />
                  </div>
                  {o.source && (
                    <div className="mt-2">
                      <ChannelBadge source={o.source} viaDeliveryApp={o.via_delivery_app} />
                    </div>
                  )}
                  <div className="mt-4 flex flex-wrap items-end justify-between gap-2">
                    <span className="font-mono text-xs tabular-nums text-muted-foreground">{formatDateTime(o.placed_at)}</span>
                    <span className="font-mono text-base tabular-nums text-foreground">{formatPaise(o.total_paise)}</span>
                  </div>
                </Link>
                <OrderCaseUpdates orderId={o.id} />
              </Card>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
