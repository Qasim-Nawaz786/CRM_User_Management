"use client";

export function Field({ id, label, error, children }) {
  return (
    <div className="grid min-w-0 gap-1">
      <label htmlFor={id} className="text-sm font-semibold text-[#0F3A5A]">
        {label}
      </label>
      {children}
      {error ? (
        <p id={`${id}-error`} className="text-sm text-[#9f1239]" role="alert">
          {error}
        </p>
      ) : null}
    </div>
  );
}

export const control =
  "box-border w-full min-w-0 max-w-full rounded-lg border border-slate-300 bg-white px-3 py-2.5 text-sm text-[#1b2a35] disabled:bg-slate-100";

export const fileControl =
  "block h-11 w-full min-w-0 max-w-full cursor-pointer rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-600 file:mr-3 file:rounded-md file:border-0 file:bg-[#0F3A5A] file:px-3 file:py-1 file:text-sm file:font-semibold file:text-white";

export function FormActions({ children }) {
  return (
    <div className="col-span-full mt-1 flex flex-col gap-2 border-t border-slate-200 pt-3 sm:flex-row sm:flex-wrap sm:items-center sm:justify-end [&>button]:min-h-11 [&>button]:w-full sm:[&>button]:w-auto">
      {children}
    </div>
  );
}

export function Button({ children, tone = "primary", ...props }) {
  const tones = {
    primary: "bg-[#E31E24] text-white hover:bg-[#c4191e]",
    navy: "bg-[#0F3A5A] text-white hover:bg-[#0c2e48]",
    quiet: "border border-slate-300 bg-white text-[#0F3A5A] hover:bg-slate-50",
  };
  return (
    <button
      className={`inline-flex min-h-11 items-center justify-center rounded-lg px-4 py-2 text-sm font-semibold disabled:opacity-60 ${tones[tone]}`}
      {...props}
    >
      {children}
    </button>
  );
}

export function Notice({ tone = "error", children }) {
  if (!children) return null;
  const styles = {
    error: "border-red-200 bg-red-50 text-[#9f1239]",
    success: "border-emerald-200 bg-emerald-50 text-emerald-900",
    info: "border-slate-200 bg-white text-[#0F3A5A]",
  };
  return (
    <p className={`rounded-lg border px-3 py-2 text-sm ${styles[tone]}`} role={tone === "error" ? "alert" : "status"}>
      {children}
    </p>
  );
}

export function Panel({ title, children, action }) {
  return (
    <section className="min-w-0 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        {title ? <h2 className="text-lg font-semibold text-[#0F3A5A]">{title}</h2> : null}
        {action}
      </div>
      {children}
    </section>
  );
}

export function Empty({ children }) {
  return <p className="rounded-lg bg-slate-50 px-3 py-6 text-center text-sm text-slate-600">{children}</p>;
}

export function Switch({ checked, label, onChange }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={`${label}: ${checked ? "On" : "Off"}`}
      onClick={() => onChange(!checked)}
      className={`inline-flex h-8 w-[4.5rem] items-center rounded-full px-1 text-xs font-bold text-white ${checked ? "justify-between bg-emerald-600" : "justify-between bg-[#E31E24]"}`}
    >
      {checked ? <span className="pl-1">On</span> : <span className="h-6 w-6 rounded-full bg-white" />}
      {checked ? <span className="h-6 w-6 rounded-full bg-white" /> : <span className="pr-1">Off</span>}
    </button>
  );
}

export function StatusPill({ value, overdue = false }) {
  if (overdue) return <span className="rounded-full bg-red-100 px-2 py-1 text-xs font-bold text-[#9f1239]">Overdue</span>;
  return <span className="rounded-full bg-slate-100 px-2 py-1 text-xs font-semibold text-[#0F3A5A]">{value || "—"}</span>;
}
