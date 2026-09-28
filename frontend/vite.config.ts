import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// The dev server proxies /api to the FastAPI backend so the SPA and API share
// an origin during development. In production (nginx image) the equivalent rule
// lives in nginx/default.conf.
export default defineConfig({
  plugins: [react()],
  server: {
    host: true,
    allowedHosts: [".vercel.run"],
    port: 5173,
    proxy: {
      "/api": {
        target: "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});
