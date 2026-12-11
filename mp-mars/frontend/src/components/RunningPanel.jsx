import { useEffect, useState } from "react";
import { STAGES, lastDoneIndex } from "../constants.js";
import { Card, Spinner } from "./ui.jsx";

export default function RunningPanel({ caseState }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(t);
  }, []);

  const started = caseState.run_started_at ? new Date(caseState.run_started_at).getTime() : now;
  const secs = Math.max(0, Math.floor((now - started) / 1000));
  const elapsed = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
  const next = STAGES[lastDoneIndex(caseState) + 1] || STAGES[0];

  return (
    <Card>
      <div className="flex flex-col items-center text-center py-10">
        <Spinner className="w-10 h-10 text-gold" />
        <p className="text-[11px] uppercase tracking-[0.2em] text-gold font-semibold mt-6">In progress</p>
        <h2 className="text-2xl mt-2">{next.label}</h2>
        <p className="text-muted mt-1">{next.hint}…</p>
        <p className="font-mono text-3xl mt-6 text-ink-2">{elapsed}</p>
        <p className="text-xs text-muted mt-4 max-w-sm">
          A full run usually takes 1–3 minutes on Groq. You can leave this page; the case keeps running and
          its progress is saved.
        </p>
      </div>
    </Card>
  );
}
