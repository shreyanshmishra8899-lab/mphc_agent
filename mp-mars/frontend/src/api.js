// Thin wrapper over the FastAPI backend.
// - Local: same origin (served by uvicorn) or proxied by Vite in dev.
// - Vercel: set VITE_API_URL to the backend, e.g. https://<user>-mp-mars.hf.space

export const API_BASE = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");
const KEY_STORAGE = "mpmars_access_key";

function accessKey() {
  try { return localStorage.getItem(KEY_STORAGE) || ""; } catch { return ""; }
}

function withKey(options) {
  const key = accessKey();
  if (!key) return options;
  return { ...options, headers: { ...(options.headers || {}), "X-Access-Key": key } };
}

async function request(path, options = {}, retried = false) {
  const res = await fetch(`${API_BASE}${path}`, withKey(options));
  if (res.status === 401 && !retried) {
    // backend has MPMARS_ACCESS_KEY set: ask once, remember it, retry
    const key = window.prompt("This MP-MARS server needs an access key:");
    if (key) {
      try { localStorage.setItem(KEY_STORAGE, key.trim()); } catch { /* storage unavailable */ }
      return request(path, options, true);
    }
  }
  if (!res.ok) {
    let detail;
    try {
      detail = (await res.json()).detail;
    } catch {
      detail = await res.text().catch(() => "");
    }
    throw new Error(detail || `${res.status} ${res.statusText}`);
  }
  return res;
}

const json = (body) => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

export const api = {
  health: () => request("/health").then((r) => r.json()),
  listCases: () => request("/cases").then((r) => r.json()),
  getCase: (id) => request(`/cases/${id}`).then((r) => r.json()),
  createCase: (bench, registration) =>
    request("/cases", json({ bench, registration })).then((r) => r.json()),
  uploadPdfs: (id, files) => {
    const form = new FormData();
    for (const f of files) form.append("files", f);
    return request(`/cases/${id}/chargesheet?async_run=1`, { method: "POST", body: form }).then((r) => r.json());
  },
  uploadText: (id, pageTexts) =>
    request(`/cases/${id}/chargesheet_text?async_run=1`, json({ page_texts: pageTexts })).then((r) => r.json()),
  submitAnswers: (id, answers) =>
    request(`/cases/${id}/answers?async_run=1`, json({ answers })).then((r) => r.json()),
  getDraft: (id) => request(`/cases/${id}/draft`).then((r) => r.text()),
  docxUrl: (id) => {
    const key = accessKey();
    return `${API_BASE}/cases/${id}/draft.docx${key ? `?key=${encodeURIComponent(key)}` : ""}`;
  },
};
