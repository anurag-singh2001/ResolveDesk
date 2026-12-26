import { useCallback, useMemo, useRef } from "react";
import { useLocation, useNavigate } from "react-router-dom";

export type FilterValue = string | number | boolean;
type Filters = Record<string, FilterValue>;
/** Widens the literal types that `as const` or inference would give the defaults. */
type Values<D extends Filters> = {
  [K in keyof D]: D[K] extends boolean ? boolean : D[K] extends number ? number : string;
};

/** The values each filter accepts: a list or a test. Leave a filter out while its choices are
 * still loading, so a valid address is not thrown away early. */
export type Allowed<D extends Filters> = {
  [K in keyof D]?: readonly Values<D>[K][] | ((value: Values<D>[K]) => boolean);
};

export interface FiltersState<D extends Filters> {
  values: Values<D>;
  /** Changes the named filters and leaves the others as they are. */
  set: (patch: Partial<Values<D>>) => void;
  /** Puts every filter back to its default. */
  clear: () => void;
  /** True when any filter differs from its default. */
  active: boolean;
}

function parse(raw: string | null, fallback: FilterValue): FilterValue | undefined {
  if (raw === null) return undefined;
  if (typeof fallback === "boolean") return raw === "1" ? true : raw === "0" ? false : undefined;
  // Page numbers and day counts: whole numbers only.
  if (typeof fallback === "number") return /^-?\d{1,15}$/.test(raw) ? Number(raw) : undefined;
  return raw;
}

const print = (v: FilterValue) => (typeof v === "boolean" ? (v ? "1" : "0") : String(v));

function read<D extends Filters>(params: URLSearchParams, defaults: D, allowed: Allowed<D> | undefined): Values<D> {
  const out: Filters = {};
  for (const key of Object.keys(defaults)) {
    const value = parse(params.get(key), defaults[key]);
    const rule = allowed?.[key] as readonly FilterValue[] | ((v: FilterValue) => boolean) | undefined;
    const ok = value !== undefined && (!rule || (typeof rule === "function" ? rule(value) : rule.includes(value)));
    out[key] = ok ? value : defaults[key];
  }
  return out as Values<D>;
}

/** Filters kept in the address, so a refresh, a shared link and Back show the same view.
 * Changes replace the current history entry: Back leaves the page instead of stepping through
 * every filter tried. A value the address gets wrong falls back to its default, a default is
 * not written, and other parameters, the hash and the history state stay.
 *
 * `useFilters({ reason: "", sort: "oldest", mine: false }, { sort: ["oldest", "newest"] })` */
export function useFilters<D extends Filters>(defaults: D, allowed?: Allowed<D>): FiltersState<D> {
  const location = useLocation();
  const navigate = useNavigate();
  const rules = useRef({ defaults, allowed });
  rules.current = { defaults, allowed };

  // The address as it will be after every change made so far. Two `set` calls in one event both
  // run before the next render, and the second must not undo the first.
  const at = useRef({ location, search: location.search });
  if (at.current.location !== location) at.current = { location, search: location.search };

  const write = useCallback(
    (patch: Filters) => {
      const { location: from, search } = at.current;
      const known = rules.current.defaults;
      const params = new URLSearchParams(search);
      for (const [key, value] of Object.entries(patch)) {
        if (!(key in known) || value === undefined) continue;
        if (value === known[key]) params.delete(key);
        else params.set(key, print(value));
      }
      const query = params.toString();
      if (query === new URLSearchParams(search).toString()) return;
      at.current = { location: from, search: query ? `?${query}` : "" };
      navigate({ pathname: from.pathname, search: query, hash: from.hash }, { replace: true, state: from.state });
    },
    [navigate],
  );

  const set = useCallback((patch: Partial<Values<D>>) => write(patch as Filters), [write]);
  const clear = useCallback(() => write(rules.current.defaults), [write]);

  // Same object while nothing changed, so `values` can be a dependency of a request.
  const next = read(new URLSearchParams(location.search), defaults, allowed);
  const signature = JSON.stringify(next);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const values = useMemo(() => next, [signature]);
  const active = Object.keys(defaults).some((key) => next[key] !== defaults[key]);

  return { values, set, clear, active };
}
