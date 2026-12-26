// Display helpers only: labels and dates. No business rules here.

export function humanize(slug: string | null | undefined): string {
  if (!slug) return "n/a";
  const s = slug.replace(/[_-]+/g, " ").trim();
  return s.charAt(0).toUpperCase() + s.slice(1);
}

// Generic vertical-pack order sources; any other source (a delivery app such as "swiggy") is
// shown by its own name.
const CHANNEL_NAMES: Record<string, string> = {
  pos: "In store",
  pickup_app: "Pickup app",
  delivery_app: "Own delivery app",
  // An acronym: capitalising the first letter would give "Ondc".
  ondc: "ONDC",
};

/** Where an order was placed, for people: "In store", "Swiggy". Null when unknown. */
export function channelLabel(source: string | null | undefined): string | null {
  if (!source) return null;
  return CHANNEL_NAMES[source] ?? humanize(source);
}

export function categoryLabel(slug: string | null | undefined): string {
  return slug ? humanize(slug) : "Not categorised yet";
}

const dateTimeFmt = new Intl.DateTimeFormat(undefined, {
  day: "numeric",
  month: "short",
  year: "numeric",
  hour: "numeric",
  minute: "2-digit",
});
const timeFmt = new Intl.DateTimeFormat(undefined, { hour: "numeric", minute: "2-digit" });

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "n/a";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "n/a" : dateTimeFmt.format(d);
}

export function formatTime(iso: string | null | undefined): string {
  if (!iso) return "n/a";
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? "n/a" : timeFmt.format(d);
}

/** "5 min", "3 h", "2 d" since `iso`. */
export function age(iso: string | null | undefined, now: number = Date.now()): string {
  if (!iso) return "n/a";
  const t = new Date(iso).getTime();
  if (Number.isNaN(t)) return "n/a";
  const mins = Math.max(0, Math.floor((now - t) / 60000));
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins} min`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours} h`;
  return `${Math.floor(hours / 24)} d`;
}

const LANGUAGE_NAMES: Record<string, string> = { en: "English", "hi-Latn": "Hinglish", hi: "Hindi" };

/** The customer's language as a person reads it, never the raw code. */
export function languageLabel(code: string | null | undefined): string {
  return (code && LANGUAGE_NAMES[code]) || "English";
}

export function shortId(id: string | null | undefined): string {
  return id ? id.slice(0, 8) : "n/a";
}
