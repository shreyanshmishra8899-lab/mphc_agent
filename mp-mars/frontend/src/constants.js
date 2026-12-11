export const PETITION_LABELS = {
  regular_bail: "Regular Bail",
  anticipatory_bail: "Anticipatory Bail",
  default_bail: "Default Bail",
  quashing_482: "Quashing of FIR",
};

export const BENCHES = ["Jabalpur", "Indore", "Gwalior"];
export const REGISTRATIONS = ["M.Cr.C.", "Cr.A.", "Cr.R.", "W.P."];

// Pipeline stages in run order; `node` is the LangGraph node name.
export const STAGES = [
  { node: "intake", label: "Chargesheet intake", hint: "Reading pages and extracting facts" },
  { node: "statute_route", label: "Statute routing", hint: "Choosing the petition type" },
  { node: "lawyer_gate", label: "Advocate's instructions", hint: "Checking what the chargesheet could not tell us" },
  { node: "evidence_judge", label: "Evidence & custody", hint: "Evidence gaps and custody arithmetic" },
  { node: "retrieval", label: "Authority retrieval", hint: "Finding and verifying provisions and judgments" },
  { node: "drafting", label: "Drafting", hint: "Writing facts and grounds" },
  { node: "citation_audit", label: "Citation audit", hint: "Checking every cited authority" },
  { node: "defect_judge", label: "Scrutiny", hint: "Registry-style defect checks" },
  { node: "export", label: "Export", hint: "Assembling the petition" },
];

const STATUS_TO_STAGE = {
  intake_done: "intake",
  routed: "statute_route",
  awaiting_advocate: "lawyer_gate",
  lawyer_gate_clear: "lawyer_gate",
  lawyer_gate_exhausted: "lawyer_gate",
  evidence_checked: "evidence_judge",
  retrieved: "retrieval",
  drafted: "drafting",
  citation_audited: "citation_audit",
  defects_found: "defect_judge",
  defects_clear: "defect_judge",
  exported: "export",
};

/** Index of the last completed stage (-1 = none). */
export function lastDoneIndex(state) {
  const node = state?.running ? state.current_node : STATUS_TO_STAGE[state?.status];
  return node ? STAGES.findIndex((s) => s.node === node) : -1;
}

export const STATUS_STYLE = {
  exported: { label: "Draft ready", cls: "bg-verdant-soft text-verdant border-verdant/30" },
  awaiting_advocate: { label: "Awaiting advocate", cls: "bg-gold-soft text-gold border-gold/40" },
  failed: { label: "Failed", cls: "bg-claret-soft text-claret border-claret/30" },
  interrupted: { label: "Interrupted", cls: "bg-claret-soft text-claret border-claret/30" },
  created: { label: "New", cls: "bg-white text-muted border-rule" },
};

export function statusStyle(state) {
  if (state?.running) return { label: "Running", cls: "bg-ink text-white border-ink" };
  return STATUS_STYLE[state?.status] || { label: (state?.status || "new").replaceAll("_", " "), cls: "bg-white text-muted border-rule" };
}

export function formatDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return d.toLocaleString("en-IN", { day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });
}
