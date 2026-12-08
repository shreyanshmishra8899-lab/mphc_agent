import { useRef, useState } from "react";
import { api } from "../api.js";
import { Alert, Button, Card, Spinner } from "./ui.jsx";

export default function UploadPanel({ caseId, onStarted, title = "Lodge the chargesheet" }) {
  const [tab, setTab] = useState("pdf");
  const [files, setFiles] = useState([]);
  const [pages, setPages] = useState([{ num: "1", text: "" }]);
  const [dragging, setDragging] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const inputRef = useRef(null);

  const addFiles = (list) => {
    const pdfs = [...list].filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    if (pdfs.length < list.length) setError("Only PDF files are accepted.");
    else setError(null);
    setFiles((prev) => [...prev, ...pdfs]);
  };

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      let summary;
      if (tab === "pdf") {
        if (!files.length) throw new Error("Choose at least one PDF file.");
        summary = await api.uploadPdfs(caseId, files);
      } else {
        const pageTexts = Object.fromEntries(
          pages.filter((p) => p.num.trim() && p.text.trim()).map((p) => [p.num.trim(), p.text])
        );
        if (!Object.keys(pageTexts).length) throw new Error("Add text for at least one page.");
        summary = await api.uploadText(caseId, pageTexts);
      }
      onStarted(summary);
    } catch (e) {
      setError(e.message);
      setBusy(false);
    }
  };

  const tabCls = (t) =>
    `px-4 py-2 text-sm font-semibold border-b-2 -mb-px ${tab === t ? "border-ink text-ink" : "border-transparent text-muted hover:text-ink"}`;

  return (
    <Card title={title} subtitle="Upload the police chargesheet. Scanned pages are OCR'd (English and Hindi).">
      <div className="flex gap-2 border-b border-rule mb-5">
        <button className={tabCls("pdf")} onClick={() => setTab("pdf")}>Upload PDF</button>
        <button className={tabCls("text")} onClick={() => setTab("text")}>Paste page text</button>
      </div>

      {tab === "pdf" ? (
        <div>
          <div
            onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => { e.preventDefault(); setDragging(false); addFiles(e.dataTransfer.files); }}
            onClick={() => inputRef.current?.click()}
            className={`cursor-pointer border-2 border-dashed px-6 py-12 text-center transition ${dragging ? "border-gold bg-gold-soft" : "border-rule bg-parchment/50 hover:border-ink"}`}
          >
            <svg className="w-10 h-10 mx-auto text-gold" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true">
              <path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z" />
              <path d="M14 3v5h5M12 17v-6M9.5 13.5 12 11l2.5 2.5" />
            </svg>
            <p className="font-serif mt-3">Drop chargesheet PDF(s) here</p>
            <p className="text-xs text-muted mt-1">or click to browse · several files are read in order</p>
            <input ref={inputRef} type="file" accept="application/pdf" multiple hidden onChange={(e) => addFiles(e.target.files)} />
          </div>
          {files.length > 0 && (
            <ul className="mt-4 divide-y divide-rule border border-rule bg-white">
              {files.map((f, i) => (
                <li key={i} className="flex items-center justify-between px-4 py-2 text-sm">
                  <span className="truncate">{f.name} <span className="text-muted">· {(f.size / 1024).toFixed(0)} KB</span></span>
                  <button className="text-muted hover:text-claret text-xs" onClick={() => setFiles(files.filter((_, j) => j !== i))}>Remove</button>
                </li>
              ))}
            </ul>
          )}
        </div>
      ) : (
        <div className="space-y-3">
          {pages.map((p, i) => (
            <div key={i} className="flex gap-3">
              <input
                value={p.num}
                onChange={(e) => setPages(pages.map((x, j) => (j === i ? { ...x, num: e.target.value } : x)))}
                className="w-16 border border-rule bg-white px-2 py-2 text-sm text-center"
                aria-label="Page number"
              />
              <textarea
                value={p.text}
                onChange={(e) => setPages(pages.map((x, j) => (j === i ? { ...x, text: e.target.value } : x)))}
                rows={5}
                placeholder={`Text of page ${p.num || i + 1}`}
                className="flex-1 border border-rule bg-white px-3 py-2 text-sm font-mono"
              />
              {pages.length > 1 && (
                <button className="text-muted hover:text-claret text-xs self-start mt-2" onClick={() => setPages(pages.filter((_, j) => j !== i))}>Remove</button>
              )}
            </div>
          ))}
          <Button variant="outline" onClick={() => setPages([...pages, { num: String(pages.length + 1), text: "" }])}>+ Add page</Button>
        </div>
      )}

      {error && <div className="mt-4"><Alert>{error}</Alert></div>}
      <div className="mt-6 flex justify-end">
        <Button onClick={submit} disabled={busy}>{busy && <Spinner />}Start drafting</Button>
      </div>
    </Card>
  );
}
