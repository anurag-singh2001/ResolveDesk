import architecture from "../../../docs/developer/architecture.md?raw";
import workflows from "../../../docs/developer/workflows.md?raw";
import database from "../../../docs/developer/database.md?raw";
import rag from "../../../docs/developer/rag.md?raw";
import operations from "../../../docs/developer/operations.md?raw";
import schema from "../../../docs/developer/schema.md?raw";
import api from "../../../docs/developer/api.md?raw";
import workLog from "../../../docs/developer/work-log.md?raw";
import process from "../../../docs/developer/maintenance.md?raw";
import epics from "../../../docs/EPICS.md?raw";

export function readSprints(text: string) {
  const history = [...text.matchAll(/^\| (\d+) \| ([^|\r\n]+) \| ([^|\r\n]+) \|\s*$/gm)]
    .map(([, number, dates, goal]) => ({ number: Number(number), dates, goal }));
  const active = history.find(s => /^Active\b/i.test(s.dates));
  const stories = [...text.matchAll(/^- \[([x~ ])\] (S(\d+)\.[\w.]+) (.+?) \((\d+) SP\b/gm)]
    .map(([, status, id, sprint, title, size]) => ({
      status: status === "x" ? "Verified" : status === "~" ? "In progress" : "Open",
      id, sprint: Number(sprint), title, points: Number(size),
    }));
  // Between sprints keep the last verified total visible, even with a future backlog.
  const completed = history.filter(row => {
    const items = stories.filter(s => s.sprint === row.number);
    return items.length && items.every(s => s.status === "Verified");
  }).map(row => row.number);
  const current = active?.number ?? (completed.length ? Math.max(...completed) : undefined);
  return { history, active: active?.number, current, stories };
}

export const tracker = readSprints(epics);

export function progress(number: number | undefined) {
  const stories = tracker.stories.filter(s => s.sprint === number);
  const total = stories.reduce((sum, s) => sum + s.points, 0);
  const done = stories.reduce((sum, s) => sum + (s.status === "Verified" ? s.points : 0), 0);
  return { stories, total, done };
}

export const guides = [
  { id: "overview", title: "Overview", text: "", group: "Start here" },
  { id: "architecture", title: "Architecture", text: architecture, group: "System" },
  { id: "workflows", title: "Case workflows", text: workflows, group: "System" },
  { id: "rag", title: "RAG & PDF indexing", text: rag, group: "System" },
  { id: "database", title: "Database", text: database, group: "System" },
  { id: "operations", title: "Setup & operations", text: operations, group: "System" },
  { id: "api", title: "HTTP endpoints", text: api, group: "Reference" },
  { id: "schema", title: "Data dictionary", text: schema, group: "Reference" },
  { id: "progress", title: "Sprint progress", text: "", group: "Delivery" },
  { id: "log", title: "Work log", text: workLog, group: "Delivery" },
  { id: "maintenance", title: "Documentation rules", text: process, group: "Delivery" },
].map(g => {
  const [intro, ...parts] = g.text.replace(/\r/g, "").replace(/^# [^\n]+\n/, "").split(/^## /m);
  const sections = parts.map((part, i) => {
    const [title, ...lines] = part.trim().split("\n");
    const anchor = title.toLowerCase().replace(/[^a-z0-9_]+/g, "-").replace(/^-|-$/g, "");
    return { title, body: lines.join("\n"), anchor: anchor || String(i) };
  });
  return { ...g, intro, sections, path: g.id === "overview" ? "/docs" : "/docs/" + g.id };
});

export function searchGuides(query: string) {
  const q = query.trim().toLowerCase();
  if (!q) return [];
  return guides.flatMap(g => [
    { label: g.title, body: g.intro, path: g.path, guide: "" },
    ...(g.id === "progress" ? tracker.stories.map(s => ({
      label: s.id + " " + s.title, body: "", path: g.path + "#" + s.id, guide: g.title,
    })) : []),
    ...g.sections.map(s => ({ label: s.title, body: s.body, path: g.path + "#" + s.anchor, guide: g.title })),
  ]).filter(s => (s.label + " " + s.body).toLowerCase().includes(q))
    .sort((a, b) => Number(b.label.toLowerCase().includes(q)) - Number(a.label.toLowerCase().includes(q)));
}
