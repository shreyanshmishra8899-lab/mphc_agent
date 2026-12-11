// Backend URL, from VITE_API_URL (frontend/.env locally, Vercel env vars in
// production). Empty means same origin - the Vite dev proxy in vite.config.js.
export const API_URL = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
