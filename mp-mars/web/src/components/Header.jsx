import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api.js";
import { SealIcon } from "./ui.jsx";

export default function Header() {
  const [health, setHealth] = useState(null);

  useEffect(() => {
    let alive = true;
    const check = () =>
      api.health().then((h) => alive && setHealth(h)).catch(() => alive && setHealth({ backend_down: true }));
    check();
    const t = setInterval(check, 30000);
    return () => { alive = false; clearInterval(t); };
  }, []);

  let dot = "bg-white/40", text = "Checking…";
  if (health?.backend_down) { dot = "bg-red-400"; text = "Backend offline"; }
  else if (health) {
    if (!health.llm_available) { dot = "bg-amber-400"; text = "Groq unreachable — check GROQ_API_KEY"; }
    else if (health.model_ok === false) { dot = "bg-red-400"; text = `Model "${health.model}" not available to your key — set GROQ_MODEL in .env`; }
    else { dot = "bg-emerald-400"; text = `Groq · ${health.model}`; }
  }

  return (
    <header className="bg-ink text-white border-b-4 border-gold">
      <div className="max-w-7xl mx-auto px-6 py-4 flex items-center justify-between gap-6">
        <Link to="/" className="flex items-center gap-3 group">
          <SealIcon className="w-10 h-10 text-gold" />
          <div>
            <div className="font-serif text-xl tracking-wide">MP-MARS</div>
            <div className="text-[11px] uppercase tracking-[0.18em] text-white/60">
              Petition Drafting · High Court of Madhya Pradesh
            </div>
          </div>
        </Link>
        <div className="flex items-center gap-2 text-xs text-white/75" title={text}>
          <span className={`w-2 h-2 rounded-full ${dot}`} />
          <span className="hidden sm:inline">{text}</span>
        </div>
      </div>
    </header>
  );
}
