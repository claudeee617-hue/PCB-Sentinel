import { defineConfig } from "vite";

// Preview hostname is provided by the environment at startup when available.
const previewHosts = (process.env.PCB_SENTINEL_PREVIEW_HOSTS || "ffwti1r1x4-3000.agent37.app")
  .split(",")
  .map((h) => h.trim())
  .filter(Boolean);

export default defineConfig({
  server: {
    host: "0.0.0.0",
    port: 3000,
    allowedHosts: previewHosts,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
  preview: {
    host: "0.0.0.0",
    port: 3000,
    allowedHosts: previewHosts,
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
  build: { outDir: "dist", emptyOutDir: true },
});
