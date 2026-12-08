import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development the API runs separately; in production FastAPI serves this build itself.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": { target: "http://127.0.0.1:8000", changeOrigin: true },
    },
  },
  build: { sourcemap: false, chunkSizeWarningLimit: 600 },
});
