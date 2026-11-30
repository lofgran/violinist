/**
 * vite.config.js — build/dev settings for the Svelte frontend.
 *
 * Two ways the frontend runs:
 *   npm run dev    Vite dev server at http://localhost:5173 with live reload.
 *                  Calls to /api/... are forwarded ("proxied") to the Python
 *                  server at :8000, so the code uses the same URLs in both modes.
 *   npm run build  Writes the finished app to frontend/dist/, which FastAPI
 *                  serves at http://localhost:8000 in normal use.
 */

import { svelte } from "@sveltejs/vite-plugin-svelte";
import { defineConfig } from "vite";

// Port of the FastAPI server (scripts/run.sh starts it there).
const API_PORT = 8000;

export default defineConfig({
  plugins: [svelte()],
  server: {
    port: 5173,
    strictPort: true, // fail loudly instead of silently picking another port
    proxy: {
      "/api": `http://127.0.0.1:${API_PORT}`,
    },
  },
  build: {
    outDir: "dist",
    emptyOutDir: true,
  },
});
