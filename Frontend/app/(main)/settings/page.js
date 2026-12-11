"use client";

import { useState } from "react";
import { useSession } from "@/components/Session";
import { Button, Field, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/useResource";

const DAYS = [
  [1, "Monday"],
  [2, "Tuesday"],
  [3, "Wednesday"],
  [4, "Thursday"],
  [5, "Friday"],
  [6, "Saturday"],
  [7, "Sunday"],
];

export default function SettingsPage() {
  const { user } = useSession();
  const settings = useResource(user?.role === "CEO" ? "/api/settings" : "", user?.role === "CEO");
  const holidays = useResource(user?.role === "CEO" ? "/api/holidays" : "", user?.role === "CEO");
  const [form, setForm] = useState(null);
  const [holiday, setHoliday] = useState({ holiday_date: "", name: "" });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const draft = form || settings.data;

  if (user && user.role !== "CEO") return <Notice>Only the CEO can change attendance settings.</Notice>;
  if (!draft) return <p aria-busy="true">Loading settings…</p>;

  function toggleDay(day) {
    const offs = new Set(draft.weekly_offs);
    if (offs.has(day)) offs.delete(day);
    else offs.add(day);
    setForm({ ...draft, weekly_offs: Array.from(offs).sort() });
  }

  async function save(event) {
    event.preventDefault();
    setError("");
    try {
      const saved = await api("/api/settings", { method: "PUT", body: draft });
      setForm(saved);
      setMessage("Attendance settings saved.");
    } catch (err) {
      setError(err.message);
    }
  }

  async function addHoliday(event) {
    event.preventDefault();
    try {
      await api("/api/holidays", { method: "POST", body: holiday });
      setHoliday({ holiday_date: "", name: "" });
      holidays.reload();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="grid gap-5">
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Attendance settings</h1>
      <p className="text-sm text-slate-600">{draft.rule}</p>
      <Notice>{error}</Notice>
      <Notice tone="success">{message}</Notice>
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 md:grid-cols-2" onSubmit={save}>
        {["morning_start", "morning_end", "evening_start", "evening_end", "night_start", "night_end"].map((key) => (
          <Field key={key} id={key} label={key.replaceAll("_", " ")}>
            <input id={key} className={control} value={draft[key]} onChange={(event) => setForm({ ...draft, [key]: event.target.value })} />
          </Field>
        ))}
        <Field id="grace_minutes" label="Grace minutes"><input id="grace_minutes" className={control} type="number" min="0" max="120" value={draft.grace_minutes} onChange={(event) => setForm({ ...draft, grace_minutes: Number(event.target.value) })} /></Field>
        <Field id="half_day_hours" label="Half-day threshold hours"><input id="half_day_hours" className={control} value={draft.half_day_hours} onChange={(event) => setForm({ ...draft, half_day_hours: event.target.value })} /></Field>
        <fieldset className="md:col-span-2">
          <legend className="text-sm font-semibold text-[#0F3A5A]">Weekly offs</legend>
          <div className="mt-2 flex flex-wrap gap-3">
            {DAYS.map(([day, label]) => (
              <label key={day} className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={draft.weekly_offs.includes(day)} onChange={() => toggleDay(day)} />
                {label}
              </label>
            ))}
          </div>
        </fieldset>
        <label className="flex min-w-0 items-start gap-2 text-sm md:col-span-2">
          <input type="checkbox" checked={draft.leave_counts_as_present} onChange={(event) => setForm({ ...draft, leave_counts_as_present: event.target.checked })} />
          Count approved leave as present in the attendance percentage
        </label>
        <FormActions><Button type="submit">Save settings</Button></FormActions>
      </form>
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 sm:grid-cols-2" onSubmit={addHoliday}>
        <h2 className="col-span-full font-semibold text-[#0F3A5A]">Holidays</h2>
        <Field id="holiday_date" label="Date"><input id="holiday_date" type="date" className={control} required value={holiday.holiday_date} onChange={(event) => setHoliday({ ...holiday, holiday_date: event.target.value })} /></Field>
        <Field id="holiday_name" label="Name"><input id="holiday_name" className={control} required value={holiday.name} onChange={(event) => setHoliday({ ...holiday, name: event.target.value })} /></Field>
        <FormActions><Button type="submit">Add holiday</Button></FormActions>
        <ul className="col-span-full min-w-0 text-sm">
          {holidays.data?.items?.map((item) => (
            <li key={item.id} className="flex min-w-0 items-center justify-between gap-3 border-t border-slate-100 py-2">
              <span className="min-w-0 break-words">{item.holiday_date} · {item.name}</span>
              <button type="button" className="shrink-0 text-[#E31E24]" onClick={() => api(`/api/holidays/${item.id}`, { method: "DELETE" }).then(() => holidays.reload())}>Remove</button>
            </li>
          ))}
        </ul>
      </form>
    </div>
  );
}
