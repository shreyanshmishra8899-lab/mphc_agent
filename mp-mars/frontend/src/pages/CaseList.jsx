import { useEffect, useState, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api.js";
import { BENCHES, REGISTRATIONS, PETITION_LABELS, formatDate } from "../constants.js";
import { Alert, Button, Card, Spinner, StatusBadge } from "../components/ui.jsx";

function NewCaseForm({ onCancel }) {
  const navigate = useNavigate();
  const [bench, setBench] = useState("Jabalpur");
  const [registration, setRegistration] = useState("M.Cr.C.");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const { case_id } = await api.createCase(bench, registration);
      navigate(`/cases/${case_id}`);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  const select = "mt-1 w-full border border-rule bg-white px-3 py-2 text-sm focus:outline-none focus:border-ink";
  return (
    <Card title="File a new case" subtitle="Choose the bench and registration. The chargesheet is uploaded on the next screen.">
      <form onSubmit={submit} className="grid sm:grid-cols-[1fr_1fr_auto] gap-4 items-end">
        <label className="text-sm font-semibold">
          Bench
          <select className={select} value={bench} onChange={(e) => setBench(e.target.value)}>
            {BENCHES.map((b) => <option key={b}>{b}</option>)}
          </select>
        </label>
        <label className="text-sm font-semibold">
          Registration
          <select className={select} value={registration} onChange={(e) => setRegistration(e.target.value)}>
            {REGISTRATIONS.map((r) => <option key={r}>{r}</option>)}
          </select>
        </label>
        <div className="flex gap-2">
          <Button type="button" variant="outline" onClick={onCancel}>Cancel</Button>
          <Button type="submit" disabled={busy}>{busy && <Spinner />}Create case</Button>
        </div>
      </form>
      {error && <div className="mt-4"><Alert>{error}</Alert></div>}
    </Card>
  );
}

export default function CaseList() {
  const navigate = useNavigate();
  const [cases, setCases] = useState(null);
  const [error, setError] = useState(null);
  const [showNew, setShowNew] = useState(false);

  const load = useCallback(() => {
    api.listCases().then((c) => { setCases(c); setError(null); }).catch((e) => setError(e.message));
  }, []);

  useEffect(() => { load(); }, [load]);
  // refresh while any case is running so its status updates in the register
  useEffect(() => {
    if (!cases?.some((c) => c.running)) return;
    const t = setInterval(load, 4000);
    return () => clearInterval(t);
  }, [cases, load]);

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between gap-4 double-rule pb-4">
        <div>
          <p className="text-xs uppercase tracking-[0.2em] text-gold font-semibold">Register</p>
          <h1 className="text-3xl mt-1">Case Register</h1>
          <p className="text-sm text-muted mt-1">All cases drafted on this machine, most recent first.</p>
        </div>
        {!showNew && <Button variant="gold" onClick={() => setShowNew(true)}>+ File new case</Button>}
      </div>

      {showNew && <NewCaseForm onCancel={() => setShowNew(false)} />}
      {error && <Alert>Could not load cases: {error}. Is the backend running on port 8000?</Alert>}

      <div className="bg-paper border border-rule overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="text-left text-[11px] uppercase tracking-wider text-muted bg-parchment border-b border-rule">
              <th className="px-4 py-3 font-semibold">Case</th>
              <th className="px-4 py-3 font-semibold">Applicant</th>
              <th className="px-4 py-3 font-semibold">FIR / Police Station</th>
              <th className="px-4 py-3 font-semibold">Petition</th>
              <th className="px-4 py-3 font-semibold">Bench</th>
              <th className="px-4 py-3 font-semibold">Status</th>
              <th className="px-4 py-3 font-semibold">Last updated</th>
            </tr>
          </thead>
          <tbody>
            {cases === null && !error && (
              <tr><td colSpan={7} className="px-4 py-10 text-center text-muted"><Spinner className="w-5 h-5 inline" /></td></tr>
            )}
            {cases?.length === 0 && (
              <tr>
                <td colSpan={7} className="px-4 py-14 text-center">
                  <p className="font-serif text-lg">No cases yet</p>
                  <p className="text-muted mt-1">File a new case to draft your first petition.</p>
                </td>
              </tr>
            )}
            {cases?.map((c, i) => (
              <tr
                key={c.case_id}
                onClick={() => navigate(`/cases/${c.case_id}`)}
                className={`cursor-pointer border-b border-rule/60 hover:bg-gold-soft/50 ${i % 2 ? "bg-parchment/40" : ""}`}
              >
                <td className="px-4 py-3 font-mono text-xs text-ink-2">
                  <div>{c.registration || "M.Cr.C."}</div>
                  <div className="text-muted">{c.case_id}</div>
                </td>
                <td className="px-4 py-3 font-serif">{c.applicant_name || <span className="text-muted italic">Not yet extracted</span>}</td>
                <td className="px-4 py-3">
                  {c.fir_number ? `FIR ${c.fir_number}` : "—"}
                  {c.police_station && <div className="text-xs text-muted">P.S. {c.police_station}</div>}
                </td>
                <td className="px-4 py-3">{PETITION_LABELS[c.petition_type] || "—"}</td>
                <td className="px-4 py-3">{c.bench || "—"}</td>
                <td className="px-4 py-3"><StatusBadge state={c} /></td>
                <td className="px-4 py-3 text-muted whitespace-nowrap">{formatDate(c.updated_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
