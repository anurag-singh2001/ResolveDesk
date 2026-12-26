import { memo, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { API_URL } from "../api/client";
import { Logo } from "../components/AppShell";
import { ThemeSwitcher } from "../components/theme";
import { useHeaderClearance } from "../lib/headerClearance";
import { renderMarkdown } from "../manual";
import { Activity, Sprint } from "./Delivery";
import { guides, searchGuides } from "./handbook";
import "./developer.css";

type Guide = (typeof guides)[number];

const system = [
  ["React", "Web client", "/docs/architecture#find-the-screen-for-a-change"],
  ["FastAPI", "Authenticated API", "/docs/api"],
  ["Case engine", "Rules or LangGraph", "/docs/workflows"],
  ["PostgreSQL", "RLS & pgvector", "/docs/database"],
];

const indexing = [
  ["Extract", "Every page", "#from-pdf-bytes-to-complete-windows"],
  ["Split", "Overlapping text", "#from-pdf-bytes-to-complete-windows"],
  ["Embed", "Up to 512 tokens", "#embeddings-and-storage"],
  ["Store", "384 dimensions", "#embeddings-and-storage"],
];

function Flow({ steps }: { steps: string[][] }) {
  return <ol className="doc-flow">
    {steps.map(([label, detail, to], index) => <li key={label}>
      <Link to={to}>
        <span className="doc-label">0{index + 1}</span>
        <strong>{label}</strong><small>{detail}</small>
      </Link>
    </li>)}
  </ol>;
}

function Overview() {
  return <>
    <p className="max-w-2xl leading-7 text-muted-foreground">Follow an order from the customer’s screen to a verified outcome. Inspect tenant boundaries, policy evidence and the code behind each step.</p>
    <h2 className="mt-8 font-semibold">System map</h2>
    <Flow steps={system} />
    <div className="doc-feature">
      <div className="doc-label">Policy intelligence</div>
      <h2><Link to="/docs/rag">How policy retrieval works ↗</Link></h2>
      <p>Trace a PDF from page extraction to vector storage. Staff can inspect published PDFs. The case agent currently retrieves published Markdown sections.</p>
    </div>
    <div className="mt-7 grid gap-5 lg:grid-cols-2">
      <Sprint compact />
      <div className="grid gap-2 text-sm">
        <Link className="doc-row" to="/docs/operations">Set up a local environment</Link>
        <Link className="doc-row" to="/docs/schema">Inspect the database tables</Link>
        <Link className="doc-row" to="/docs/log">Review recent changes</Link>
      </div>
    </div>
  </>;
}

const Markdown = memo(function Markdown({ text }: { text: string }) {
  return <div dangerouslySetInnerHTML={{ __html: renderMarkdown(text) }} />;
});

function Contents({ guide }: { guide: Guide }) {
  return <nav aria-label="On this page" className="doc-contents">
    {guide.sections.map(s => <Link key={s.anchor} to={"#" + s.anchor}>{s.title}</Link>)}
  </nav>;
}

function Page({ guide }: { guide: Guide }) {
  return <>
    <main className="min-w-0">
      <div className="doc-label">{guide.group} / {guide.title}</div>
      <h1>{guide.id === "overview" ? "Developer handbook" : guide.title}</h1>
      {guide.id === "overview" && <Overview />}
      {guide.id === "progress" && <Sprint />}
      {guide.id === "rag" && <Flow steps={indexing} />}
      {guide.id === "api" && <a className="text-sm underline" href={API_URL + "/docs"} target="_blank" rel="noreferrer">Open Swagger UI on the running API ↗</a>}
      {guide.sections.length > 0 && <details className="doc-mobile-index">
        <summary>On this page</summary><Contents guide={guide} />
      </details>}
      {guide.id === "log" && <Activity />}
      <article className="manual">
        <Markdown text={guide.intro} />
        {guide.sections.map(s => <section key={s.anchor}>
          <h2 id={s.anchor}><Link to={"#" + s.anchor}>{s.title}</Link></h2>
          <Markdown text={s.body} />
        </section>)}
      </article>
    </main>
    {guide.sections.length > 0 && <aside className="doc-index">
      <div className="doc-label">On this page</div>
      <Contents guide={guide} />
    </aside>}
  </>;
}

export default function DeveloperDocs() {
  const { pathname, hash } = useLocation();
  const navigate = useNavigate();
  const guide = guides.find(g => g.path === pathname.replace(/\/$/, ""));
  const [query, setQuery] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const header = useRef<HTMLElement>(null);
  useHeaderClearance(header);
  const searching = !!query.trim();
  const results = searchGuides(query);
  // Layout effect: a plain effect runs after the page shows, and a "/" pressed in between was lost.
  useLayoutEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (e.key === "/" && !e.ctrlKey && !e.altKey && !e.metaKey && document.activeElement !== input.current) {
        e.preventDefault();
        input.current?.focus();
      }
      if (e.key === "Escape") setQuery("");
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, []);
  // The same: run late, this cleared what was typed as soon as the page showed.
  useLayoutEffect(() => { setQuery(""); }, [pathname, hash]);
  useEffect(() => {
    const target = !searching && hash ? document.getElementById(hash.slice(1)) : null;
    (target ?? document.documentElement).scrollIntoView?.();
  }, [pathname, hash, searching]);
  return <div className="developer">
    <header ref={header}>
      <div className="doc-bar">
        <Link to="/docs"><Logo /></Link>
        <label className="doc-search">
          <input ref={input} type="search" aria-label="Search docs" placeholder="Search docs" value={query} onChange={e => setQuery(e.target.value)} />
          {!query && <kbd>/</kbd>}
        </label>
        <Link to="/" className="text-xs sm:text-sm">Back to app</Link>
        <ThemeSwitcher />
      </div>
      <select className="doc-picker" aria-label="Documentation page" value={guide?.path ?? ""} onChange={e => { setQuery(""); navigate(e.target.value); }}>
        {!guide && <option value="">Choose a page</option>}
        {guides.map(g => <option key={g.id} value={g.path}>{g.title}</option>)}
      </select>
    </header>
    <div className="doc-layout">
      <nav className="doc-nav" aria-label="Developer handbook">
        {guides.map((g, i) => <div key={g.id}>
          {guides[i - 1]?.group !== g.group && <div className="doc-label">{g.group}</div>}
          <Link to={g.path} aria-current={!searching && guide === g ? "page" : undefined} onClick={() => setQuery("")}>{g.title}</Link>
        </div>)}
      </nav>
      {searching ? <main>
        <h1>Search results</h1>
        <p role="status" className="mb-4 text-sm text-muted-foreground">{results.length === 1 ? "1 match" : results.length ? results.length + " matches" : "No matches. Try a table, endpoint or story ID."}</p>
        {results.map(r => <Link className="doc-row" key={r.path} to={r.path} onClick={() => setQuery("")}>
          <span>{r.label}{r.guide && <small className="block text-muted-foreground">{r.guide}</small>}</span>
        </Link>)}
      </main> : guide ? <Page key={guide.id} guide={guide}/> : <main><h1>Page not found</h1><Link to="/docs">Open the developer handbook</Link></main>}
    </div>
  </div>;
}
