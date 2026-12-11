import { useState } from "react";
import { api } from "../api.js";
import { Alert, Button, Card, Spinner } from "./ui.jsx";

const MULTILINE = new Set(["grounds_emphasis", "undertakings", "prior_applications", "personal_hardship"]);

export default function QuestionsPanel({ caseState, onStarted }) {
  const gaps = caseState.gap_list || [];
  const questions = caseState.advocate_questions || [];
  const [answers, setAnswers] = useState({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);

  const groups = gaps.reduce((acc, g) => {
    (acc[g.group] = acc[g.group] || []).push(g);
    return acc;
  }, {});

  const submit = async (e) => {
    e.preventDefault();
    const filled = Object.fromEntries(Object.entries(answers).filter(([, v]) => v.trim()).map(([k, v]) => [k, v.trim()]));
    if (!Object.keys(filled).length) return setError("Answer at least one question.");
    setBusy(true);
    setError(null);
    try {
      onStarted(await api.submitAnswers(caseState.case_id, filled));
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <Card
      title="Advocate's instructions required"
      subtitle={`The chargesheet does not settle ${gaps.length} point${gaps.length === 1 ? "" : "s"}. Unanswered points appear in the draft as [TO PROVIDE].`}
    >
      {questions.length > 0 && (
        <div className="mb-6 border-l-4 border-gold bg-gold-soft/60 px-4 py-3">
          <p className="text-[11px] uppercase tracking-wider text-gold font-semibold mb-1">Questions from the drafting agent</p>
          <div className="text-sm whitespace-pre-wrap font-serif leading-relaxed">{questions[questions.length - 1]}</div>
        </div>
      )}
      <form onSubmit={submit} className="space-y-6">
        {Object.entries(groups).map(([group, items]) => (
          <fieldset key={group}>
            <legend className="font-serif text-base text-ink mb-3 w-full double-rule pb-1">{group}</legend>
            <div className="grid md:grid-cols-2 gap-4">
              {items.map((g) => (
                <label key={g.field} className={`text-sm ${MULTILINE.has(g.field) ? "md:col-span-2" : ""}`}>
                  <span className="font-semibold">{g.label}</span>
                  <textarea
                    rows={MULTILINE.has(g.field) ? 3 : 1}
                    value={answers[g.field] || ""}
                    onChange={(e) => setAnswers({ ...answers, [g.field]: e.target.value })}
                    className="mt-1 w-full border border-rule bg-white px-3 py-2 text-sm focus:outline-none focus:border-ink resize-y"
                  />
                </label>
              ))}
            </div>
          </fieldset>
        ))}
        {error && <Alert>{error}</Alert>}
        <div className="flex justify-end">
          <Button type="submit" disabled={busy}>{busy && <Spinner />}Submit instructions &amp; resume</Button>
        </div>
      </form>
    </Card>
  );
}
