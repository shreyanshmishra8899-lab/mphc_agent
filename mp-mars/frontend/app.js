// MP-MARS frontend — talks to the FastAPI backend served from the same origin.
const API = "";

const $ = (sel) => document.querySelector(sel);

let caseId = localStorage.getItem("mpmars_case_id") || null;
let elapsedTimer = null;

function setCaseId(id) {
  caseId = id;
  localStorage.setItem("mpmars_case_id", id);
  $("#case-id-display").textContent = `Case ID: ${id}`;
  $("#panel-intake").classList.remove("hidden");
}

async function api(path, options = {}) {
  const res = await fetch(`${API}${path}`, options);
  if (!res.ok) {
    let detail;
    try { detail = (await res.json()).detail; } catch { detail = await res.text(); }
    throw new Error(detail || `${res.status} ${res.statusText}`);
  }
  return res;
}

// ---- health ----
async function checkHealth() {
  const el = $("#health");
  try {
    const res = await api("/health");
    const data = await res.json();
    el.textContent = data.ollama_available
      ? `Ollama OK (${data.model})`
      : `Ollama unreachable (expected: ${data.model}) — run "ollama serve"`;
    el.className = "health " + (data.ollama_available ? "health-ok" : "health-bad");
  } catch (e) {
    el.textContent = "Backend unreachable";
    el.className = "health health-bad";
  }
}

// ---- progress UI while a long pipeline call is in flight ----
function startProgress(label) {
  const box = $("#run-progress");
  box.classList.remove("hidden");
  $("#run-progress-label").textContent = label;
  const start = Date.now();
  elapsedTimer = setInterval(() => {
    const s = Math.floor((Date.now() - start) / 1000);
    const m = Math.floor(s / 60);
    const ss = String(s % 60).padStart(2, "0");
    $("#run-elapsed").textContent = `${m}:${ss}`;
  }, 1000);
  setFormsDisabled(true);
}

function stopProgress() {
  $("#run-progress").classList.add("hidden");
  clearInterval(elapsedTimer);
  setFormsDisabled(false);
}

function setFormsDisabled(disabled) {
  document.querySelectorAll("button, input, textarea, select").forEach((el) => {
    if (el.id !== "btn-refresh-state") el.disabled = disabled;
  });
}

function showError(msg) {
  const el = $("#result-error");
  el.textContent = msg;
  el.classList.remove("hidden");
  $("#panel-result").classList.remove("hidden");
}

function clearError() {
  $("#result-error").classList.add("hidden");
}

// ---- rendering a pipeline result summary ----
function renderSummary(summary) {
  clearError();
  $("#raw-state").textContent = JSON.stringify(summary, null, 2);

  if (summary.error) {
    showError(summary.error);
  }

  if (summary.awaiting_advocate) {
    renderQuestions(summary);
    $("#panel-questions").classList.remove("hidden");
    $("#panel-result").classList.add("hidden");
  } else {
    $("#panel-questions").classList.add("hidden");
    renderResult(summary);
  }
}

function renderQuestions(summary) {
  $("#gate-round").textContent = summary.gap_list ? "" : "";
  $("#advocate-questions-text").textContent =
    (summary.advocate_questions && summary.advocate_questions[summary.advocate_questions.length - 1]) ||
    "(no question text returned)";

  const form = $("#answers-form");
  form.innerHTML = "";
  const groups = {};
  for (const gap of summary.gap_list || []) {
    groups[gap.group] = groups[gap.group] || [];
    groups[gap.group].push(gap);
  }
  for (const [group, items] of Object.entries(groups)) {
    const wrap = document.createElement("div");
    wrap.className = "field-group";
    const title = document.createElement("div");
    title.className = "field-group-title";
    title.textContent = group;
    wrap.appendChild(title);
    for (const item of items) {
      const label = document.createElement("label");
      label.textContent = item.label;
      const textarea = document.createElement("textarea");
      textarea.dataset.field = item.field;
      label.appendChild(textarea);
      wrap.appendChild(label);
    }
    form.appendChild(wrap);
  }
}

function renderResult(summary) {
  $("#panel-result").classList.remove("hidden");
  const badge = $("#result-status");
  badge.textContent = `status: ${summary.status}`;
  badge.className = "status-badge " +
    (summary.status === "exported" ? "status-exported" :
     summary.error ? "status-error" : "status-awaiting");

  const list = $("#defect-list");
  list.innerHTML = "";
  for (const d of summary.defect_checks || []) {
    const li = document.createElement("li");
    li.className = d.status === "ok" ? "defect-ok" : `defect-${d.severity}`;
    li.textContent = `[${d.check_id}] ${d.status.toUpperCase()}${d.status === "defect" ? ` (${d.severity})` : ""} — ${d.detail}`;
    list.appendChild(li);
  }

  const docxBtn = $("#btn-download-docx");
  if (summary.final_docx_path) {
    docxBtn.href = `${API}/cases/${caseId}/draft.docx`;
    docxBtn.classList.remove("hidden");
  } else {
    docxBtn.classList.add("hidden");
  }
  $("#draft-text").classList.add("hidden");
}

// ---- actions ----
$("#btn-create-case").addEventListener("click", async () => {
  try {
    const res = await api("/cases", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        bench: $("#bench").value,
        registration: $("#registration").value,
      }),
    });
    const data = await res.json();
    setCaseId(data.case_id);
  } catch (e) {
    alert(`Could not create case: ${e.message}`);
  }
});

$("#btn-load-case").addEventListener("click", async () => {
  const id = $("#load-case-id").value.trim();
  if (!id) return;
  try {
    const res = await api(`/cases/${id}`);
    const state = await res.json();
    setCaseId(id);
    renderSummary({
      case_id: state.case_id,
      status: state.status,
      petition_type: state.petition_type,
      awaiting_advocate: state.awaiting_advocate,
      advocate_questions: state.advocate_questions,
      gap_list: state.gap_list,
      defect_checks: state.defect_checks,
      final_document_path: state.final_document_path,
      final_docx_path: state.final_docx_path,
      error: state.error,
    });
  } catch (e) {
    alert(`Could not load case ${id}: ${e.message}`);
  }
});

// tabs
document.querySelectorAll(".tab-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
    document.querySelectorAll(".tab-content").forEach((c) => c.classList.remove("active"));
    btn.classList.add("active");
    $(`#tab-${btn.dataset.tab}`).classList.add("active");
  });
});

// text-paste page rows
function addPageRow(pageNum = "") {
  const container = $("#page-rows");
  const row = document.createElement("div");
  row.className = "page-row";
  const existingCount = container.children.length;
  row.innerHTML = `
    <input type="text" class="page-num" placeholder="page #" value="${pageNum || existingCount + 1}">
    <textarea class="page-text" placeholder="OCR text for this page"></textarea>
    <button type="button" class="secondary small remove-row">×</button>
  `;
  row.querySelector(".remove-row").addEventListener("click", () => row.remove());
  container.appendChild(row);
}
$("#btn-add-page").addEventListener("click", () => addPageRow());
addPageRow("1");

async function runPipeline(path, options, label) {
  startProgress(label);
  try {
    const res = await api(path, options);
    const summary = await res.json();
    renderSummary(summary);
  } catch (e) {
    showError(e.message);
  } finally {
    stopProgress();
  }
}

$("#btn-submit-pdf").addEventListener("click", () => {
  if (!caseId) return alert("Create or load a case first.");
  const files = $("#pdf-files").files;
  if (!files.length) return alert("Choose at least one PDF file.");
  const formData = new FormData();
  for (const f of files) formData.append("files", f);
  runPipeline(
    `/cases/${caseId}/chargesheet`,
    { method: "POST", body: formData },
    "Running pipeline on uploaded PDF(s)…"
  );
});

$("#btn-submit-text").addEventListener("click", () => {
  if (!caseId) return alert("Create or load a case first.");
  const page_texts = {};
  document.querySelectorAll("#page-rows .page-row").forEach((row) => {
    const num = row.querySelector(".page-num").value.trim();
    const text = row.querySelector(".page-text").value;
    if (num && text) page_texts[num] = text;
  });
  if (!Object.keys(page_texts).length) return alert("Add text for at least one page.");
  runPipeline(
    `/cases/${caseId}/chargesheet_text`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ page_texts }),
    },
    "Running pipeline on pasted text…"
  );
});

$("#btn-submit-answers").addEventListener("click", () => {
  if (!caseId) return;
  const answers = {};
  document.querySelectorAll("#answers-form textarea").forEach((ta) => {
    if (ta.value.trim()) answers[ta.dataset.field] = ta.value.trim();
  });
  runPipeline(
    `/cases/${caseId}/answers`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ answers }),
    },
    "Submitting answers and resuming pipeline…"
  );
});

$("#btn-view-draft").addEventListener("click", async () => {
  if (!caseId) return;
  try {
    const res = await api(`/cases/${caseId}/draft`);
    const text = await res.text();
    const pre = $("#draft-text");
    pre.textContent = text;
    pre.classList.remove("hidden");
  } catch (e) {
    alert(`Could not fetch draft: ${e.message}`);
  }
});

$("#btn-refresh-state").addEventListener("click", async () => {
  if (!caseId) return;
  try {
    const res = await api(`/cases/${caseId}`);
    const state = await res.json();
    $("#raw-state").textContent = JSON.stringify(state, null, 2);
  } catch (e) {
    alert(`Could not fetch state: ${e.message}`);
  }
});

// ---- init ----
checkHealth();
setInterval(checkHealth, 30000);
if (caseId) {
  $("#load-case-id").value = caseId;
}
