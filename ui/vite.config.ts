import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// One classic (IIFE) script and one stylesheet, so build_preview.py can inline both
// into a file that runs from file:// without a server.
export default defineConfig({
  plugins: [react()],
  define: { "process.env.NODE_ENV": JSON.stringify("production") },
  build: {
    modulePreload: false,
    cssCodeSplit: false,
    sourcemap: false,
    rolldownOptions: {
      input: "src/main.tsx",
      output: { format: "iife", entryFileNames: "app.js", assetFileNames: "app[extname]" },
    },
  },
  test: { include: ["src/**/*.test.ts"] },
});
