import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api.js";
import { PETITION_LABELS, formatDate } from "../constants.js";
import Stepper from "../components/Stepper.jsx";
import UploadPanel from "../components/UploadPanel.jsx";
import QuestionsPanel from "../components/QuestionsPanel.jsx";
import RunningPanel from "../components/RunningPanel.jsx";
import DraftPanel from "../components/DraftPanel.jsx";
import { Alert, Card, Spinner, StatusBadge } from "../components/ui.jsx";

const POLL_MS = 1500;

function Particular({ label, value }) {
  return (
    <div className="flex justify-between gap-3 py-1.5 border-b border-rule/60 last:border-0 text-sm">
      <dt className="text-muted">{label}</dt>
      <dd className="text-right font-medium">{value || "—"}</dd>
    </div>
  );
}

export default function CaseView() {
  const { caseId } = useParams();
  const [state, setState] = useState(null);
  const [error, setError] = useState(null);

  const load = useCallback(
    () => api.getCase(caseId).then((s) => { setState(s); setError(null); }).catch((e) => setError(e.message)),
    [caseId]
  );

  useEffect(() => { setState(null); load(); }, [load]);

  // live progress: poll while a run is in progress
  useEffect(() => {
    if (!state?.running) return;
    const t = setInterval(load, POLL_MS);
    return () => clearInterval(t);
  }, [state?.running, load]);

  const onStarted = (summary) => setState((prev) => ({ ...prev, ...summary }));

  if (error && !state) return <Alert>Could not open case {caseId}: {error}</Alert>;
  if (!state) return <div className="py-20 text-center text-muted"><Spinner className="w-6 h-6 inline" /></div>;

  const facts = state.facts || {};
  const fv = (k) => facts[k]?.value;
  const hasChargesheet = Boolean(state.page_texts && Object.keys(state.page_texts).length) || Boolean(state.source_files?.length);
  const failed = ["failed", "interrupted"].includes(state.status);

  let main;
  if (state.running) main = <RunningPanel caseState={state} />;
  else if (!hasChargesheet || failed)
    main = <UploadPanel caseId={caseId} onStarted={onStarted} title={failed ? "Upload the chargesheet again" : undefined} />;
  else if (state.awaiting_advocate)
    main = (
      <div className="space-y-6">
        {state.error && (
          <UploadPanel caseId={caseId} onStarted={onStarted}
            title="The last run hit an error — upload the chargesheet again to re-run it" />
        )}
        <QuestionsPanel caseState={state} onStarted={onStarted} />
      </div>
    );
  else if (state.status === "exported") main = <DraftPanel caseState={state} />;
  else
    main = (
      <Card title="Run did not finish">
        <p className="text-sm text-muted">Status: {state.status}. Upload the chargesheet again to restart.</p>
        <div className="mt-4"><UploadPanel caseId={caseId} onStarted={onStarted} /></div>
      </Card>
    );

  return (
    <div className="space-y-6">
      <div className="double-rule pb-4">
        <Link to="/" className="text-xs uppercase tracking-[0.2em] text-gold font-semibold hover:underline">← Case Register</Link>
        <div className="flex flex-wrap items-center gap-3 mt-2">
          <h1 className="text-3xl">
            {state.registration || "M.Cr.C."} <span className="text-muted">·</span>{" "}
            {fv("applicant_name") || <span className="italic text-muted">New case</span>}
          </h1>
          <StatusBadge state={state} />
        </div>
        <p className="text-sm text-muted mt-1">
          Case {state.case_id} · High Court of Madhya Pradesh, {state.bench || "Jabalpur"}
          {state.petition_type && <> · {PETITION_LABELS[state.petition_type] || state.petition_type}</>}
        </p>
      </div>

      {state.error && <Alert>{state.error}</Alert>}

      <div className="grid lg:grid-cols-[280px_1fr] gap-6 items-start">
        <aside className="space-y-6 lg:sticky lg:top-6">
          <Card title="Proceedings">
            <Stepper caseState={state} />
          </Card>
          {hasChargesheet && (
            <Card title="Particulars">
              <dl>
                <Particular label="FIR" value={fv("fir_number")} />
                <Particular label="Police station" value={fv("police_station")} />
                <Particular label="District" value={fv("district")} />
                <Particular label="Sections" value={(state.sections_charged || []).join(", ")} />
                <Particular label="Arrested" value={fv("date_of_arrest")} />
                <Particular label="Custody days" value={state.custody_days ?? null} />
                <Particular label="Law regime" value={state.regime === "post_bnss" ? "BNS / BNSS" : state.regime === "pre_bnss" ? "IPC / CrPC" : null} />
                <Particular label="Updated" value={formatDate(state.updated_at)} />
              </dl>
            </Card>
          )}
        </aside>
        <div className="min-w-0">{main}</div>
      </div>
    </div>
  );
}
