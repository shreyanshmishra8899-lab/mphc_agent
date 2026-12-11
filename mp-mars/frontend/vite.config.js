import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";

// Dev only (npm run dev). The app calls VITE_API_URL directly (frontend/.env);
// if that is left empty, API calls fall back to this proxy to the local backend.
const backend = "http://localhost:8000";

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
