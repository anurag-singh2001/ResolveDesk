/// <reference types="vitest" />
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";
import { developerActivity } from "./developerActivity";

// The user manuals live in ../docs/manual (one source for the repo docs and the in-app Help),
// so the dev server must be allowed to read one level up.
const repoRoot = fileURLToPath(new URL("..", import.meta.url));

export default defineConfig({
  plugins: [react(), developerActivity(repoRoot)],
  server: { port: 5173, fs: { allow: [repoRoot] } },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test/setup.ts"],
    testTimeout: 30000,
    css: false,
  },
});
