import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react({ jsxImportSource: "#words" })],
  build: { outDir: "../../marketmind/web", emptyOutDir: true, assetsInlineLimit: 0, chunkSizeWarningLimit: 900 },
  // One copy of the word book: made ready ahead of time, Vite would load a second one with its own language.
  optimizeDeps: { exclude: ["#words/jsx-runtime", "#words/jsx-dev-runtime"], include: ["react/jsx-runtime", "react/jsx-dev-runtime"] },
  server: { proxy: { "/api": "http://127.0.0.1:8750", "/ws": { target: "ws://127.0.0.1:8750", ws: true } } },
  test: { environment: "jsdom", include: ["src/**/*.test.{ts,tsx}"] },
});
