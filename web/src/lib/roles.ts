import type { Role } from "../api/types";

export const ROLE_LABEL: Record<Role, string> = {
  customer: "Customer",
  location_manager: "Location manager",
  franchisee_owner: "Franchisee owner",
  hq_owner: "HQ owner",
};

export function roleLabel(role: string): string {
  return ROLE_LABEL[role as Role] ?? role;
}

export function isStaff(role: string | undefined): boolean {
  return role === "location_manager" || role === "franchisee_owner" || role === "hq_owner";
}

export interface NavItem {
  to: string;
  label: string;
  icon: "home" | "orders" | "cases" | "approvals" | "help" | "dev" | "insights" | "dashboard" | "growth" | "privacy" | "policies" | "channels";
}

/** Which screens a role sees. The API still enforces access on every call. */
export function canSeeInsights(role: string | undefined): boolean {
  return role === "hq_owner" || role === "franchisee_owner";
}

/** The HQ home (S23): the landing page for HQ and franchisee owners. Location managers keep
 * the queue as theirs (owner decision, 25 December 2026). */
export function canSeeHome(role: string | undefined): boolean {
  return role === "hq_owner" || role === "franchisee_owner";
}

/** Growth is staff-only and only where the tenant's growth flag is on (GET /me). */
export function canSeeGrowth(role: string | undefined, growthEnabled: boolean | undefined): boolean {
  return isStaff(role) && growthEnabled === true;
}

export function navFor(role: string, growthEnabled = false): NavItem[] {
  if (role === "customer") {
    return [
      { to: "/orders", label: "My orders", icon: "orders" },
      { to: "/cases", label: "My cases", icon: "cases" },
      { to: "/policies", label: "Our policies", icon: "policies" },
      { to: "/privacy", label: "Privacy & data", icon: "privacy" },
      { to: "/help", label: "Help", icon: "help" },
    ];
  }
  if (isStaff(role)) {
    return [
      ...(canSeeHome(role) ? [{ to: "/home", label: "Home", icon: "home" as const }] : []),
      { to: "/queue", label: "Cases to handle", icon: "cases" },
      { to: "/cases", label: "Cases", icon: "cases" },
      { to: "/dashboard", label: "Dashboard", icon: "dashboard" },
      { to: "/segments", label: "Segments", icon: "insights" },
      ...(canSeeInsights(role) ? [{ to: "/insights", label: "Insights", icon: "insights" as const }] : []),
      ...(canSeeGrowth(role, growthEnabled) ? [{ to: "/growth", label: "Growth", icon: "growth" as const }] : []),
      ...(role === "hq_owner" && growthEnabled ? [{ to: "/growth/brands", label: "Brand signals", icon: "growth" as const }] : []),
      ...(canSeeGrowth(role, growthEnabled) ? [{ to: "/growth/calendar", label: "Campaign calendar", icon: "growth" as const }] : []),
      ...(canSeeInsights(role) ? [{ to: "/channels", label: "Channels", icon: "channels" as const }] : []),
      ...(role === "hq_owner" ? [{ to: "/privacy-requests", label: "Privacy requests", icon: "privacy" as const }] : []),
      { to: "/policies", label: "Policies", icon: "policies" },
      { to: "/help", label: "Help", icon: "help" },
    ];
  }
  return [{ to: "/help", label: "Help", icon: "help" }];
}

export function homePath(role: string): string {
  if (role === "customer") return "/orders";
  if (canSeeHome(role)) return "/home";
  return isStaff(role) ? "/queue" : "/help";
}

/** Whether a role may open a tenant-app path, mirroring the route table in App.tsx. Used to
 * decide if a "come back to where you were" link is safe for the person who just signed in:
 * another role's page goes to their own home instead of "Page not found". The API still
 * enforces access on every call; this only chooses where to land. */
export function canOpen(path: string, role: string, growthEnabled = false): boolean {
  const p = path.split(/[?#]/)[0].replace(/\/+$/, "") || "/";
  const staff = isStaff(role);
  const customer = role === "customer";
  const under = (prefix: string) => p === prefix || p.startsWith(prefix + "/");
  if (p === "/" || p === "/login") return false;
  if (under("/orders") || under("/privacy")) return customer && /^\/(orders(\/[^/]+(\/report)?)?|privacy(\/export)?)$/.test(p);
  if (under("/privacy-requests") || under("/demo") || under("/dev")) return role === "hq_owner";
  if (under("/growth/brands")) return role === "hq_owner" && canSeeGrowth(role, growthEnabled);
  if (under("/growth")) return canSeeGrowth(role, growthEnabled);
  if (under("/insights") || under("/channels")) return canSeeInsights(role);
  if (p === "/home") return canSeeHome(role);
  if (under("/queue") || under("/approvals") || under("/dashboard") || under("/segments")) return staff;
  if (under("/cases") || under("/policies") || under("/help")) return customer || staff;
  return false;
}
