import { Children, cloneElement, forwardRef, isValidElement, useCallback, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from "react";
import type { ButtonHTMLAttributes, ReactElement, ReactNode } from "react";
import { ApiError, errorMessage } from "../api/client";
import type { Tone } from "../lib/stages";

export function cx(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(" ");
}

// ChaiUI buttons. The old names keep working: primary = solid, secondary = outline, ghost = quiet.
// Only ONE solid button per screen; use soft on cards.
type Variant = "solid" | "outline" | "soft" | "quiet" | "danger" | "primary" | "secondary" | "ghost";

const VARIANT: Record<Variant, string> = {
  solid:
    "btn-asym h-9 gap-2 bg-neutral-900 px-4 text-white enabled:hover:bg-black/90 enabled:active:bg-neutral-600 dark:bg-white dark:text-black dark:enabled:hover:bg-neutral-200 dark:enabled:active:bg-neutral-400",
  outline: "btn-asym-mirror h-9 gap-2 border border-border bg-transparent px-4 text-foreground enabled:hover:bg-neutral-100 enabled:active:bg-neutral-200 dark:enabled:hover:bg-white/5 dark:enabled:active:bg-white/15",
  soft: "h-8 rounded-md bg-primary px-3 font-semibold text-primary-foreground enabled:hover:bg-primary/90 enabled:active:bg-primary/75",
  quiet: "h-8 rounded-md px-2.5 text-muted-foreground enabled:hover:bg-muted enabled:hover:text-foreground enabled:active:bg-border enabled:active:text-foreground",
  danger:
    "h-9 rounded-md border border-red-600/50 px-4 text-red-700 enabled:hover:bg-red-600/10 enabled:active:bg-red-600/20 dark:border-red-400/50 dark:text-red-400",
  primary: "",
  secondary: "",
  ghost: "",
};
VARIANT.primary = VARIANT.solid;
VARIANT.secondary = VARIANT.outline;
VARIANT.ghost = VARIANT.quiet;

const CELL = "col-start-1 row-start-1 inline-flex min-w-0 items-center justify-center gap-2";

function ArrowUpRight() {
  return (
    <svg viewBox="0 0 16 16" className="-ml-1 h-4 w-4" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M4.5 11.5l7-7M5.5 4.5h6v6" />
    </svg>
  );
}

/** While `loading` the button is disabled and keeps its width: the busy label and spinner share the
 * idle label's grid cell, so the cell is always as wide as the wider of the two. Without a
 * `busyLabel` the spinner covers the label, which stays the button's name.
 * A browser drops focus from a button that becomes disabled, so it is put back afterwards, unless
 * the person or the page has moved it elsewhere. */
export const Button = forwardRef<
  HTMLButtonElement,
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; loading?: boolean; busyLabel?: string }
>(function Button({
  variant = "primary",
  loading = false,
  busyLabel,
  className,
  children,
  disabled,
  ...rest
}, ref) {
  const solid = variant === "solid" || variant === "primary";
  const own = useRef<HTMLButtonElement>(null);
  const hadFocus = useRef(false);
  useImperativeHandle(ref, () => own.current as HTMLButtonElement, []);
  // Before paint: the browser has not taken the focus away yet when `loading` starts.
  useLayoutEffect(() => {
    if (loading) {
      hadFocus.current = document.activeElement === own.current;
      return;
    }
    const nowhere = !document.activeElement || document.activeElement === document.body;
    if (hadFocus.current && nowhere) own.current?.focus({ preventScroll: true });
    hadFocus.current = false;
  }, [loading]);
  return (
    <button
      {...rest}
      ref={own}
      disabled={disabled || loading}
      aria-busy={loading || undefined}
      className={cx(
        "inline-flex items-center justify-center gap-2 text-sm font-medium transition-colors duration-base",
        // Pressed shows at once; busy stays full strength so it does not look merely disabled.
        "enabled:active:duration-0 motion-safe:enabled:active:translate-y-px",
        loading ? "cursor-wait" : "disabled:cursor-not-allowed disabled:opacity-60",
        VARIANT[variant],
        className,
      )}
    >
      <span className="grid min-w-0 items-center justify-items-center">
        <span
          aria-hidden={loading && busyLabel ? true : undefined}
          className={cx(CELL, loading && (busyLabel ? "invisible" : "opacity-0"))}
        >
          {children}
          {solid && <ArrowUpRight />}
        </span>
        {busyLabel && (
          <span aria-hidden={loading ? undefined : true} className={cx(CELL, !loading && "invisible")}>
            <Spinner className="h-4 w-4" />
            {busyLabel}
          </span>
        )}
        {loading && !busyLabel && (
          <span className={CELL}>
            <Spinner className="h-4 w-4" />
          </span>
        )}
      </span>
    </button>
  );
});

// Status is coloured text on a thin outline. Never a filled pill.
type BadgeTone = Tone | "purple" | "muted" | "live";

const TONE: Record<BadgeTone, string> = {
  neutral: "border-border text-foreground",
  accent: "border-border text-foreground",
  success: "border-green-600/40 text-green-700 dark:border-green-400/40 dark:text-green-400",
  warning: "border-yellow-600/40 text-yellow-700 dark:border-yellow-400/40 dark:text-yellow-400",
  danger: "border-red-600/40 text-red-700 dark:border-red-400/40 dark:text-red-400",
  info: "border-yellow-600/40 text-yellow-700 dark:border-yellow-400/40 dark:text-yellow-400",
  purple: "border-purple-600/40 text-purple-700 dark:border-purple-400/40 dark:text-purple-400",
  muted: "border-border text-muted-foreground",
  live: "border-border text-foreground",
};

export function Badge({ tone = "neutral", children, className }: { tone?: BadgeTone; children: ReactNode; className?: string }) {
  return (
    <span
      className={cx(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-full border px-2 py-0.5 text-xs font-medium",
        TONE[tone],
        className,
      )}
    >
      {tone === "live" && <span className="live-dot h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />}
      {children}
    </span>
  );
}

export function Card({ children, className }: { children: ReactNode; className?: string }) {
  return <div className={cx("card-chai", className)}>{children}</div>;
}

export function Spinner({ className }: { className?: string }) {
  return (
    <svg className={cx("animate-spin text-current motion-reduce:animate-none", className ?? "h-5 w-5")} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeOpacity="0.25" strokeWidth="4" />
      <path d="M22 12a10 10 0 0 0-10-10" stroke="currentColor" strokeWidth="4" strokeLinecap="round" />
    </svg>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center justify-center gap-3 py-16 text-sm text-muted-foreground">
      <Spinner className="h-5 w-5" />
      {label}
    </div>
  );
}

export function EmptyState({
  title,
  children,
  action,
  level = 3,
}: {
  title: string;
  children?: ReactNode;
  action?: ReactNode;
  /** Heading level. Use 2 directly under the page title, so no level is skipped. */
  level?: 2 | 3;
}) {
  const Heading = `h${level}` as const;
  return (
    <div className="card-chai flex flex-col items-center justify-center border-dashed px-6 py-14 text-center">
      <div className="mb-3 flex h-10 w-10 items-center justify-center rounded-full border border-border text-muted-foreground" aria-hidden="true">
        <svg viewBox="0 0 24 24" className="h-5 w-5" fill="none" stroke="currentColor" strokeWidth="1.8">
          <path d="M6 3h8l4 4v14H6zM14 3v4h4M9 12h6M9 16h6" strokeLinecap="round" strokeLinejoin="round" />
        </svg>
      </div>
      <Heading className="font-montserrat text-sm font-semibold text-foreground">{title}</Heading>
      {children && <p className="mt-1 max-w-sm text-sm text-muted-foreground">{children}</p>}
      {action && <div className="mt-4">{action}</div>}
    </div>
  );
}

/** `onRetry` must only read data again. If it returns a promise the button is busy until it settles. */
export function ErrorState({
  error,
  onRetry,
  title = "We couldn't load this.",
}: {
  error: unknown;
  onRetry?: () => unknown;
  title?: string;
}) {
  const [retrying, retry] = useRetry(onRetry);
  return (
    <div role="alert" className="card-chai px-4 py-4 text-sm">
      <p className="font-medium text-red-700 dark:text-red-400">{title}</p>
      <p className="mt-1 text-muted-foreground">{errorMessage(error)}</p>
      {onRetry && (
        <Button variant="outline" className="mt-3" loading={retrying} busyLabel="Trying again…" onClick={retry}>
          Try again
        </Button>
      )}
    </div>
  );
}

/** Runs a re-read once at a time and says while it is running. */
export function useRetry(onRetry?: () => unknown): [boolean, () => void] {
  const [retrying, setRetrying] = useState(false);
  const running = useRef(false);
  const alive = useRef(true);
  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  const retry = async () => {
    if (!onRetry || running.current) return;
    running.current = true;
    setRetrying(true);
    try {
      await onRetry();
    } finally {
      running.current = false;
      if (alive.current) setRetrying(false);
    }
  };
  return [retrying, () => void retry()];
}

export function Alert({ tone = "danger", children }: { tone?: "danger" | "warning" | "success" | "info"; children: ReactNode }) {
  // Coloured text on a hairline card; the border stays warm and neutral.
  const text = {
    danger: "text-red-700 dark:text-red-400",
    warning: "text-yellow-700 dark:text-yellow-400",
    success: "text-green-700 dark:text-green-400",
    info: "text-foreground",
  }[tone];
  return (
    <div role={tone === "danger" ? "alert" : "status"} className={cx("card-chai px-3.5 py-3 text-sm", text)}>
      {children}
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  highlight,
  actions,
}: {
  title: string;
  subtitle?: ReactNode;
  /** One cream phrase at most; shown at the end of the lead line. */
  highlight?: string;
  actions?: ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div className="min-w-0">
        <h1 className="text-2xl font-medium tracking-tight text-foreground sm:text-3xl">{title}</h1>
        {(subtitle || highlight) && (
          <p className="mt-1.5 text-sm text-muted-foreground sm:text-base">
            {subtitle}
            {subtitle && highlight ? " " : null}
            {highlight && <span className="highlight">{highlight}</span>}
          </p>
        )}
      </div>
      {actions && <div className="flex shrink-0 gap-2">{actions}</div>}
    </div>
  );
}

/** Instead of a page whose record did not load. It has the page's heading, so arriving here is
 * announced; asking again is offered only where it can help. */
export function PageError({ error, what, onRetry }: { error: unknown; /** e.g. "this case" */ what: string; onRetry?: () => unknown }) {
  if (error instanceof ApiError && error.status === 404) {
    return <PageHeader title={`We couldn't find ${what}`} subtitle="It may not exist, or you may not have access to it." />;
  }
  return (
    <>
      <PageHeader title={`We couldn't load ${what}`} />
      <ErrorState error={error} title="Nothing to show yet." onRetry={onRetry} />
    </>
  );
}

/** Adds the hint and error links to the control whose id is `id`, however deep it sits in the JSX. */
function linkControl(node: ReactNode, id: string, describedBy: string | undefined, invalid: boolean): ReactNode {
  if (!isValidElement(node)) return node;
  const el = node as ReactElement<Record<string, unknown>>;
  if (el.props.id === id) {
    const own = el.props["aria-describedby"] as string | undefined;
    return cloneElement(el, {
      "aria-describedby": cx(own, describedBy) || undefined,
      "aria-invalid": invalid || el.props["aria-invalid"] || undefined,
    });
  }
  const kids = el.props.children as ReactNode;
  if (kids === undefined || typeof kids === "function") return el;
  return cloneElement(el, undefined, linkControls(kids, id, describedBy, invalid));
}

function linkControls(children: ReactNode, id: string, describedBy: string | undefined, invalid: boolean): ReactNode {
  return Array.isArray(children)
    ? Children.map(children, (c) => linkControl(c, id, describedBy, invalid))
    : linkControl(children, id, describedBy, invalid);
}

/** Move focus to the first field marked invalid inside `root`. False when there is none. */
export function focusFirstInvalid(root: ParentNode | null | undefined): boolean {
  const field = root?.querySelector<HTMLElement>('[aria-invalid="true"]:not([disabled])');
  field?.focus();
  return Boolean(field);
}

/** For a form's submit handler: set the field errors, then call `focusInvalid()`. Focus moves once
 * the errors are on the page. Put `formRef` on the form or its wrapper. */
export function useInvalidFocus<T extends HTMLElement = HTMLFormElement>() {
  const formRef = useRef<T>(null);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (attempt > 0) focusFirstInvalid(formRef.current);
  }, [attempt]);
  const focusInvalid = useCallback(() => setAttempt((n) => n + 1), []);
  return { formRef, focusInvalid };
}

/** The hint and `error` are linked to the control inside whose id is `htmlFor`. */
export function Field({
  label,
  htmlFor,
  hint,
  error,
  children,
}: {
  label: string;
  htmlFor: string;
  hint?: string;
  error?: string | null;
  children: ReactNode;
}) {
  const hintId = `${htmlFor}-hint`;
  const errorId = `${htmlFor}-error`;
  const describedBy = cx(error && errorId, hint && hintId) || undefined;
  return (
    <div>
      <label htmlFor={htmlFor} className="block text-sm font-medium text-foreground">
        {label}
      </label>
      <div className="mt-1.5">{linkControls(children, htmlFor, describedBy, Boolean(error))}</div>
      {error && <p id={errorId} className="mt-1.5 text-body text-red-700 dark:text-red-400">{error}</p>}
      {hint && <p id={hintId} className="mt-1.5 text-xs text-muted-foreground">{hint}</p>}
    </div>
  );
}

export const inputClass =
  "block w-full rounded-md border border-input bg-transparent px-3 py-2 text-sm text-foreground placeholder:text-muted-foreground focus:border-ring focus:outline-none focus:ring-1 focus:ring-ring disabled:opacity-60 aria-[invalid=true]:border-red-600 dark:aria-[invalid=true]:border-red-400";

// Table styling helpers: warm hairline rows, column heads are data labels (the one place caps are fine).
export const tableWrapClass = "card-chai overflow-x-auto";
export const tableClass = "w-full border-collapse text-sm";

/** A box that may scroll by itself, such as a wide table. While it does, it is a named keyboard stop,
 * so the arrow keys can scroll it; while everything fits it adds nothing. */
export function ScrollRegion({ label, className, bare = false, children }: {
  label: string;
  className?: string;
  /** No card of its own: it already sits inside one. */
  bare?: boolean;
  children: ReactNode;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [scrolls, setScrolls] = useState(false);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const measure = () => setScrolls(el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1);
    measure();
    const watch = new ResizeObserver(measure);
    watch.observe(el);
    for (const child of el.children) watch.observe(child);
    return () => watch.disconnect();
  }, [children]);
  return (
    <div ref={box} className={cx(bare ? "overflow-x-auto" : tableWrapClass, className)} {...(scrolls && { role: "region", "aria-label": label, tabIndex: 0 })}>
      {children}
    </div>
  );
}

export const thClass = "border-b border-border px-4 py-2.5 text-left text-xs font-medium uppercase tracking-wide text-muted-foreground";
export const tdClass = "border-b border-border px-4 py-3 align-top text-foreground";
export const numClass = "font-mono tabular-nums";

/** A labelled on/off switch. The label and the state word are always visible, so the control
 * never relies on colour alone. The caller passes the saved state (the component never
 * pre-sets it) and both positions have the same weight. */
export function Switch({
  id,
  label,
  stateLabel,
  checked,
  disabled,
  busy,
  onChange,
}: {
  id: string;
  label: string;
  stateLabel: string;
  checked: boolean;
  disabled?: boolean;
  /** A change is on its way: ignores clicks but, unlike `disabled`, keeps keyboard focus. */
  busy?: boolean;
  onChange: (next: boolean) => void;
}) {
  return (
    <div className="flex items-center justify-between gap-3">
      <span id={`${id}-label`} className="text-sm text-foreground">
        {label}
      </span>
      <button
        id={id}
        type="button"
        role="switch"
        aria-checked={checked}
        aria-labelledby={`${id}-label`}
        disabled={disabled}
        aria-disabled={busy || undefined}
        aria-busy={busy || undefined}
        onClick={() => !busy && onChange(!checked)}
        className="inline-flex items-center gap-2 rounded-full border border-border px-2.5 py-1 text-xs font-medium text-foreground transition-colors duration-base enabled:hover:bg-muted enabled:active:bg-border enabled:active:duration-0 disabled:opacity-50 aria-disabled:opacity-60"
      >
        <span
          aria-hidden="true"
          className={cx("h-3 w-3 rounded-full border border-foreground", checked ? "bg-foreground" : "bg-transparent")}
        />
        {stateLabel}
      </button>
    </div>
  );
}

/** A chart's legend as ordinary page text, so it wraps with the page. The words use the text colour;
 * only the key beside them carries the series colour. */
export function ChartLegend({ items }: { items: Array<{ label: string; color: string }> }) {
  return (
    <ul aria-label="Chart legend" className="mt-control flex flex-wrap justify-center gap-x-4 gap-y-1 text-caption text-foreground">
      {items.map((i) => (
        <li key={i.label} className="flex items-center gap-1.5">
          <span aria-hidden="true" className="h-2.5 w-2.5 shrink-0 rounded-sm" style={{ backgroundColor: i.color }} />
          {i.label}
        </li>
      ))}
    </ul>
  );
}

export function Dl({ items }: { items: Array<[string, ReactNode]> }) {
  return (
    <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k}>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{k}</dt>
          <dd className="mt-0.5 text-sm text-foreground [overflow-wrap:anywhere]">{v}</dd>
        </div>
      ))}
    </dl>
  );
}
