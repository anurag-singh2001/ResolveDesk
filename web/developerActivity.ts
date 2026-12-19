import { execFile } from "node:child_process";
import { promisify } from "node:util";
import type { Plugin } from "vite";

const git = promisify(execFile);
const areas: Record<string, string> = {
  "app/api": "API", "app/core": "Core", "app/rag": "Retrieval", "app/engine": "Workflows",
  "app/agents": "Agents", "app/llm": "Models", app: "Backend", web: "Web", tests: "Tests",
  migrations: "Database", docs: "Docs", scripts: "Tooling", evals: "Evaluation",
  ".github": "CI", tenants: "Tenant configuration", mocks: "Mocks", simulator: "Simulator",
};

// Nothing from filenames, commit messages, authors or diffs is returned to the browser.
export function summarizeGit(log: string) {
  return log.split("\x00").flatMap(entry => {
    const [header, ...paths] = entry.trim().split(/\r?\n/);
    const match = /^([0-9a-f]{40}) (\d{4}-\d{2}-\d{2})$/.exec(header);
    if (!match) return [];
    const changed = new Set(paths.filter(Boolean).map(path =>
      Object.entries(areas).find(([prefix]) => path.startsWith(prefix + "/"))?.[1] ?? "Project"
    ));
    return [{ sha: match[1], date: match[2], areas: [...changed].sort() }];
  });
}

export function developerActivity(root: string): Plugin {
  return {
    name: "resolvedesk-local-activity",
    apply: "serve",
    configureServer(server) {
      server.middlewares.use("/__developer/activity", async (req, res) => {
        const local = ["127.0.0.1", "::1", "::ffff:127.0.0.1"];
        if (req.method !== "GET" || req.url !== "/" || !local.includes(req.socket.remoteAddress ?? "")
          || req.headers["x-resolvedesk-docs"] !== "local" ||
          (req.headers["sec-fetch-site"] && req.headers["sec-fetch-site"] !== "same-origin")) {
          res.writeHead(404).end();
          return;
        }
        try {
          const { stdout } = await git("git", [
            "log", "-25", "--no-color", "--no-decorate", "--no-show-signature",
            "--format=%x00%H %cs", "--name-only", "--no-renames", "HEAD", "--",
          ], { cwd: root, timeout: 4000, maxBuffer: 2_000_000 });
          res.writeHead(200, { "Content-Type": "application/json", "Cache-Control": "no-store" });
          res.end(JSON.stringify(summarizeGit(stdout)));
        } catch {
          res.writeHead(503).end();
        }
      });
    },
  };
}
