import { STAGES, lastDoneIndex } from "../constants.js";

function Mark({ state }) {
  if (state === "done")
    return (
      <span className="w-6 h-6 rounded-full bg-ink text-white flex items-center justify-center">
        <svg viewBox="0 0 20 20" className="w-3.5 h-3.5" fill="currentColor" aria-hidden="true">
          <path d="M7.6 13.6 4 10l-1.4 1.4 5 5 10-10L16.2 5z" />
        </svg>
      </span>
    );
  if (state === "active")
    return <span className="block w-6 h-6 rounded-full border-2 border-gold bg-gold-soft pulse-ring" />;
  if (state === "waiting")
    return (
      <span className="w-6 h-6 rounded-full border-2 border-gold bg-gold text-white flex items-center justify-center text-xs font-bold">
        ?
      </span>
    );
  return <span className="block w-6 h-6 rounded-full border-2 border-rule bg-paper" />;
}

/** Vertical list of pipeline stages with live state. */
export default function Stepper({ caseState }) {
  const done = lastDoneIndex(caseState);
  const running = caseState?.running;
  const awaiting = !running && caseState?.awaiting_advocate;
  const finished = !running && caseState?.status === "exported";

  return (
    <ol className="relative">
      {STAGES.map((stage, i) => {
        let state = "todo";
        if (finished || i < done || (i === done && !awaiting)) state = "done";
        if (awaiting && stage.node === "lawyer_gate") state = "waiting";
        if (running && i === done + 1) state = "active";
        const last = i === STAGES.length - 1;
        return (
          <li key={stage.node} className="relative flex gap-3 pb-5">
            {!last && (
              <span className={`absolute left-[11px] top-7 bottom-0 w-0.5 ${i < done ? "bg-ink" : "bg-rule"}`} />
            )}
            <div className="relative z-10 shrink-0"><Mark state={state} /></div>
            <div className="pt-0.5">
              <div className={`text-sm ${state === "todo" ? "text-muted" : "text-ink font-semibold"}`}>
                {stage.label}
              </div>
              {(state === "active" || state === "waiting") && (
                <div className="text-xs text-gold mt-0.5">
                  {state === "waiting" ? "Waiting for your answers" : stage.hint + "…"}
                </div>
              )}
            </div>
          </li>
        );
      })}
    </ol>
  );
}
