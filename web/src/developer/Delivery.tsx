import { Link, useLocation, useNavigate } from "react-router-dom";
import { useApi } from "../lib/useApi";
import { progress, tracker } from "./handbook";

export function Sprint({ compact = false }: { compact?: boolean }) {
  const { hash } = useLocation();
  const navigate = useNavigate();
  const sprints = [...new Set(tracker.stories.map(s => s.sprint))].sort((a, b) => b - a);
  const number = compact ? tracker.current : tracker.stories.find(s => s.id === hash.slice(1))?.sprint
    ?? sprints.find(n => hash === "#sprint-" + n) ?? tracker.current;
  const { stories, total, done } = progress(number);
  const next = stories.find(s => s.status !== "Verified");
  const label = number ? "Sprint " + number : "No active sprint";
  return <>
    <div className="doc-sprint">
      <div className="flex flex-wrap items-center justify-between gap-2">
        {compact ? <Link className="font-semibold" to="/docs/progress">{label} ↗</Link> :
          <select aria-label="Sprint" value={number ?? ""} onChange={e => navigate("#sprint-" + e.target.value)}>
            {!tracker.current && <option value="">Choose a sprint</option>}
            {sprints.map(n => <option key={n} value={n}>Sprint {n}</option>)}
          </select>}
        <span className="font-mono text-xs">{done} / {total} SP</span>
      </div>
      {total > 0 && <progress aria-label="Verified story points" value={done} max={total} />}
      {total > 0 && <p>{compact && next ? "Next · " + next.id + " " + next.title :
        stories.filter(s => s.status === "Verified").length + " of " + stories.length + " stories verified"}</p>}
    </div>
    {!compact && <>
      <p className="my-4 text-sm text-muted-foreground">Estimates and status come from <code>docs/EPICS.md</code>. Only verified stories earn points. The selector covers stories with numbered sprint IDs and point estimates.</p>
      {stories.map(s => <div key={s.id} id={s.id} className={"doc-story" + (hash === "#" + s.id ? " doc-selected" : "")}>
        <code>{s.id}</code><span>{s.title}</span><span className="text-xs">{s.points} SP</span>
        <span className={s.status === "Verified" ? "doc-done" : "text-muted-foreground"}>{s.status}</span>
      </div>)}
      <h2 className="mt-8 text-xl font-semibold">Sprint history</h2>
      {[...tracker.history].reverse().map(s => <details key={s.number} className="border-b border-border py-3">
        <summary className="cursor-pointer text-sm">Sprint {s.number} · {s.dates}</summary>
        <p className="mt-3 text-sm text-muted-foreground">{s.goal}</p>
      </details>)}
    </>}
  </>;
}

interface Commit { sha: string; date: string; areas: string[] }

async function getCommits(): Promise<Commit[]> {
  const response = await fetch("/__developer/activity", { headers: { "X-ResolveDesk-Docs": "local" } });
  if (!response.ok) throw new Error("No local history");
  return response.json();
}

export function Activity() {
  const { data, loading, error, reload } = useApi(getCommits);
  return <details className="my-5 rounded-xl border border-border p-4">
    <summary className="cursor-pointer font-semibold">Recent Git activity</summary>
    <p className="my-3 text-sm text-muted-foreground">The latest 25 commits in this checkout, grouped by area. Commit subjects, file contents and author details are excluded.</p>
    <button type="button" onClick={() => void reload()} className="mb-3 text-sm underline">Refresh history</button>
    {loading ? <p>Loading commits…</p> : error ? <p>Local Git history unavailable. The reviewed entries below are still available.</p> :
      data?.map(c => <div className="doc-commit" key={c.sha}>
        <time>{c.date}</time><code>{c.sha.slice(0, 8)}</code><span>{c.areas.join(" · ") || "Merge"}</span>
      </div>)}
  </details>;
}
