import { useEffect, useState } from "react";
import { api } from "../api.js";
import { Alert, Button, Card, Spinner } from "./ui.jsx";

const MARK_RE = /(\[TO PROVIDE[^\]]*\]|\[CITATION REMOVED[^\]]*\])/;  // no /g: .test() must be stateless
const CENTERED = /^(IN THE HIGH COURT|PRINCIPAL SEAT|BENCH AT|M\.Cr\.C\.|Cr\.A\.|Cr\.R\.|W\.P\.|\(Application under|VERSUS$|AFFIDAVIT$|VERIFICATION$)/;

function Marked({ text }) {
  return text.split(MARK_RE).map((part, i) =>
    MARK_RE.test(part) ? (
      <mark key={i} className={`px-1 rounded-sm ${part.startsWith("[TO PROVIDE") ? "bg-gold-soft text-gold" : "bg-claret-soft text-claret"}`}>
        {part}
      </mark>
    ) : (
      <span key={i}>{part}</span>
    )
  );
}

function Document({ text }) {
  const blocks = text.split(/\n{2,}/);
  return (
    <article className="bg-white border border-rule shadow-[0_2px_12px_rgba(20,33,61,0.08)] mx-auto max-w-3xl px-10 sm:px-16 py-14 font-serif text-[15px] leading-8 text-ink">
      {blocks.map((block, i) => {
        const lines = block.split("\n");
        const centered = lines.every((l) => CENTERED.test(l.trim()));
        const isHeading = i === 0;
        return (
          <div key={i} className={`mb-5 ${centered ? "text-center" : "text-justify"} ${isHeading ? "font-bold tracking-wide" : ""}`}>
            {lines.map((line, j) => (
              <p key={j} className={/^(APPLICANT|RESPONDENT):$/.test(line.trim()) ? "font-bold mt-2" : ""}>
                <Marked text={line} />
              </p>
            ))}
          </div>
        );
      })}
    </article>
  );
}

export default function DraftPanel({ caseState }) {
  const [text, setText] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    setText(null);
    api.getDraft(caseState.case_id).then(setText).catch((e) => setError(e.message));
  }, [caseState.case_id, caseState.updated_at]);

  const toProvide = text ? (text.match(/\[TO PROVIDE/g) || []).length : 0;
  const removed = text ? (text.match(/\[CITATION REMOVED/g) || []).length : 0;
  const defects = (caseState.defect_checks || []).filter((d) => d.status === "defect");

  return (
    <div className="space-y-5">
      <Card
        title="Draft petition"
        subtitle="Review every paragraph before filing. Highlighted text needs the advocate's attention."
        actions={
          <a href={api.docxUrl(caseState.case_id)}>
            <Button variant="gold">Download .docx</Button>
          </a>
        }
      >
        <div className="flex flex-wrap gap-3 text-xs">
          <span className="px-2 py-1 bg-gold-soft text-gold border border-gold/30">{toProvide} placeholder{toProvide === 1 ? "" : "s"} to fill</span>
          <span className="px-2 py-1 bg-claret-soft text-claret border border-claret/30">{removed} citation{removed === 1 ? "" : "s"} removed by audit</span>
          <span className="px-2 py-1 bg-parchment text-muted border border-rule">{defects.length} scrutiny note{defects.length === 1 ? "" : "s"}</span>
        </div>
        {defects.length > 0 && (
          <details className="mt-4 text-sm">
            <summary className="cursor-pointer font-semibold text-ink">Scrutiny notes</summary>
            <ul className="mt-2 space-y-2">
              {defects.map((d) => (
                <li key={d.check_id} className="border-l-2 pl-3 border-gold">
                  <span className="font-mono text-xs mr-2">{d.check_id}</span>
                  <span className={`uppercase text-[10px] font-bold mr-2 ${d.severity === "blocking" ? "text-claret" : "text-gold"}`}>{d.severity}</span>
                  {d.detail}
                  {d.fix_hint && <div className="text-muted text-xs mt-0.5">{d.fix_hint}</div>}
                </li>
              ))}
            </ul>
          </details>
        )}
      </Card>

      {error && <Alert>Could not load the draft: {error}</Alert>}
      {!text && !error && <div className="text-center py-16 text-muted"><Spinner className="w-6 h-6 inline" /></div>}
      {text && <Document text={text} />}
    </div>
  );
}
