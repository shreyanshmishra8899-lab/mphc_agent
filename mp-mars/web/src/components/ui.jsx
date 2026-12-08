import { statusStyle } from "../constants.js";

export function Button({ variant = "primary", className = "", ...props }) {
  const base =
    "inline-flex items-center justify-center gap-2 px-4 py-2 text-sm font-semibold rounded-sm border transition disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-gold";
  const variants = {
    primary: "bg-ink text-white border-ink hover:bg-ink-2",
    gold: "bg-gold text-white border-gold hover:brightness-110",
    outline: "bg-paper text-ink border-rule hover:border-ink",
    ghost: "bg-transparent text-ink border-transparent hover:bg-gold-soft",
  };
  return <button className={`${base} ${variants[variant]} ${className}`} {...props} />;
}

export function Card({ title, subtitle, actions, children, className = "" }) {
  return (
    <section className={`bg-paper border border-rule shadow-[0_1px_0_rgba(20,33,61,0.04)] ${className}`}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-4 px-6 pt-5 pb-3 double-rule">
          <div>
            {title && <h2 className="text-lg text-ink">{title}</h2>}
            {subtitle && <p className="text-sm text-muted mt-1">{subtitle}</p>}
          </div>
          {actions && <div className="flex gap-2 shrink-0">{actions}</div>}
        </header>
      )}
      <div className="px-6 py-5">{children}</div>
    </section>
  );
}

export function StatusBadge({ state }) {
  const { label, cls } = statusStyle(state);
  return (
    <span className={`inline-flex items-center gap-1.5 px-2.5 py-0.5 text-xs font-semibold uppercase tracking-wide border rounded-sm ${cls}`}>
      {state?.running && <span className="w-1.5 h-1.5 rounded-full bg-white animate-pulse" />}
      {label}
    </span>
  );
}

export function Alert({ tone = "error", children }) {
  const tones = {
    error: "bg-claret-soft border-claret/30 text-claret",
    info: "bg-gold-soft border-gold/40 text-ink",
  };
  return <div className={`border px-4 py-3 text-sm ${tones[tone]}`}>{children}</div>;
}

export function Spinner({ className = "w-4 h-4" }) {
  return (
    <svg className={`animate-spin ${className}`} viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <circle cx="12" cy="12" r="10" stroke="currentColor" strokeOpacity="0.25" strokeWidth="3" />
      <path d="M22 12a10 10 0 0 0-10-10" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
    </svg>
  );
}

export function SealIcon({ className = "w-9 h-9" }) {
  // simple balance scales emblem
  return (
    <svg className={className} viewBox="0 0 48 48" fill="none" stroke="currentColor" strokeWidth="2" aria-hidden="true">
      <circle cx="24" cy="24" r="22" strokeOpacity="0.5" />
      <path d="M24 10v26M16 36h16M12 16h24" strokeLinecap="round" />
      <path d="M12 16l-5 10h10l-5-10zM36 16l-5 10h10l-5-10z" strokeLinejoin="round" />
      <circle cx="24" cy="10" r="1.6" fill="currentColor" />
    </svg>
  );
}
