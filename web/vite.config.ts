import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  build: { outDir: "../src/modelassay/static", emptyOutDir: true, assetsInlineLimit: 0 },
  server: { host: "127.0.0.1", port: 4500, proxy: { "/api": { target: "http://127.0.0.1:4501", changeOrigin: false } } },
  test: { include: ["src/**/*.test.ts"] },
});
