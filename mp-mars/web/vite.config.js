import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// In development (npm run dev) the FastAPI backend runs separately on :8000;
// API calls are proxied there. `npm run build` writes dist/, which FastAPI
// serves itself at http://127.0.0.1:8000/.
const backend = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react(), tailwindcss()],
  server: {
    port: 5173,
    proxy: {
      "/cases": backend,
      "/health": backend,
    },
  },
});
