"use client";

import { useMemo, useState } from "react";
import { useSession } from "@/components/Session";
import { Button, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { formatClock, formatDate, formatWhen, karachiDay, monthValue } from "@/lib/format";
import { useResource } from "@/lib/useResource";

const COLORS = {
  Present: "bg-emerald-100 text-emerald-900",
  Late: "bg-amber-100 text-amber-950",
  Absent: "bg-rose-100 text-rose-900",
  "Half day": "bg-orange-100 text-orange-950",
  "On Leave": "bg-sky-100 text-sky-950",
  Holiday: "bg-violet-100 text-violet-950",
  "Weekly off": "bg-slate-100 text-slate-700",
  Upcoming: "bg-white text-slate-500",
  "Not due": "bg-white text-slate-500",
  "Before joining": "bg-slate-50 text-slate-400",
  "Checked in": "bg-blue-100 text-blue-950",
};

function badge(status) {
  return COLORS[status] || "bg-slate-100 text-slate-700";
}

function monthCells(days) {
  if (!days?.length) return [];
  const first = new Date(`${days[0].date}T12:00:00+05:00`);
  const leading = (first.getUTCDay() + 6) % 7;
  return [...Array.from({ length: leading }, () => null), ...days];
}

export default function AttendancePage() {
  const { user } = useSession();
  const currentMonth = monthValue();
  const [draftMonth, setDraftMonth] = useState(currentMonth);
  const [draftPerson, setDraftPerson] = useState("");
  const [month, setMonth] = useState(currentMonth);
  const [person, setPerson] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const selectedPerson = person || user?.id || "";
  const selectedDraft = draftPerson || user?.id || "";
  const mine = useResource(user ? "/api/attendance/mine" : "", Boolean(user));
  const canBrowse = Boolean(user?.capabilities?.view_attendance);
  const calendar = useResource(
    user && selectedPerson ? `/api/attendance/calendar?month=${month}&employee_id=${selectedPerson}` : "",
    Boolean(user && selectedPerson),
  );
  const monthReady = Boolean(mine.data || calendar.data);
  const people = useResource(canBrowse && monthReady ? "/api/attendance/today?page_size=100" : "", canBrowse && monthReady);

  const cells = useMemo(() => monthCells(calendar.data?.days), [calendar.data]);
  const today = karachiDay(new Date());

  async function punch(action) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await api(action === "check_in" ? "/api/attendance/check-in" : "/api/attendance/check-out", { method: "POST" });
      setMessage(action === "check_in" ? "Checked in." : "Checked out.");
      mine.reload();
      if (selectedPerson === user.id) calendar.reload();
      if (canBrowse) people.reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const card = mine.data;
  const actionLabel = card?.action === "check_in" ? "Check in" : card?.action === "check_out" ? "Check out" : "";

  return (
    <div className="grid gap-4">
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Attendance</h1>
      <Notice>{error || mine.error}</Notice>
      <Notice tone="success">{message}</Notice>
      <section className="rounded-2xl bg-white p-5 shadow-sm" aria-label="My attendance today">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-[#0F3A5A]">My attendance today</h2>
            <p className="mt-1 text-sm text-slate-600">
              {card ? `${card.shift} · ${card.shift_hours}` : "Loading your shift…"}
            </p>
          </div>
          {card ? <span className={`rounded-full px-3 py-1 text-xs font-bold ${badge(card.status)}`}>{card.status}</span> : null}
        </div>
        <dl className="mt-4 grid gap-3 text-sm sm:grid-cols-2">
          <div>
            <dt className="text-slate-500">Check in</dt>
            <dd className="font-semibold text-[#0F3A5A]">{card?.check_in_at ? formatWhen(card.check_in_at) : "—"}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Check out</dt>
            <dd className="font-semibold text-[#0F3A5A]">{card?.check_out_at ? formatWhen(card.check_out_at) : "—"}</dd>
          </div>
        </dl>
        {actionLabel ? (
          <div className="mt-4">
            <Button disabled={busy || mine.loading} onClick={() => punch(card.action)}>
              {busy ? "Saving…" : actionLabel}
            </Button>
          </div>
        ) : null}
      </section>

      <form
        className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 shadow-sm sm:grid-cols-2"
        onSubmit={(event) => {
          event.preventDefault();
          setMonth(draftMonth);
          setPerson(draftPerson || user.id);
          setDraftPerson(draftPerson || user.id);
        }}
      >
        <label className="grid gap-1 text-sm font-semibold text-[#0F3A5A]" htmlFor="month">
          Month
          <input id="month" className={control} type="month" value={draftMonth} onChange={(event) => setDraftMonth(event.target.value)} />
        </label>
        <label className="grid gap-1 text-sm font-semibold text-[#0F3A5A]" htmlFor="person">
          Person
          <select
            id="person"
            className={control}
            value={selectedDraft}
            onChange={(event) => setDraftPerson(event.target.value)}
            disabled={!canBrowse}
          >
            {user ? <option value={user.id}>{user.name} (me)</option> : null}
            {people.data?.items
              ?.filter((item) => item.employee_id !== user?.id)
              .map((item) => (
                <option key={item.employee_id} value={item.employee_id}>
                  {item.name}
                </option>
              ))}
          </select>
        </label>
        <FormActions>
          <Button
            type="button"
            tone="quiet"
            onClick={() => {
              setDraftMonth(currentMonth);
              setDraftPerson(user.id);
              setMonth(currentMonth);
              setPerson(user.id);
            }}
          >
            Reset
          </Button>
          <Button type="submit">Apply</Button>
        </FormActions>
      </form>

      <div className="grid items-start gap-4 lg:grid-cols-[3fr_2fr]">
        <section className="min-w-0 rounded-2xl bg-white p-4 shadow-sm" aria-busy={calendar.loading}>
          <div className="mb-3 flex items-center justify-between gap-2">
            <h2 className="font-semibold text-[#0F3A5A]">{calendar.data?.employee_name || "Month"}</h2>
            <p className="text-sm text-slate-600">{calendar.data ? `${calendar.data.percentage}%` : ""}</p>
          </div>
          <div className="grid grid-cols-7 gap-1 text-center text-[11px] font-semibold text-slate-500 sm:text-xs">
            {["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((day) => (
              <div key={day}>{day}</div>
            ))}
          </div>
          <div className="mt-1 grid grid-cols-7 gap-1">
            {cells.map((day, index) =>
              day ? (
                <div
                  key={day.date}
                  className={`min-h-14 rounded-lg p-1 text-center sm:min-h-16 ${badge(day.status)} ${day.date === today ? "ring-2 ring-[#E31E24]" : ""}`}
                >
                  <div className="text-xs font-bold">{Number(String(day.date).slice(8))}</div>
                  <div className="mt-1 text-[10px] leading-tight sm:text-xs">{day.status}</div>
                </div>
              ) : (
                <div key={`pad-${index}`} />
              ),
            )}
          </div>
          <ul className="mt-4 flex flex-wrap gap-2 text-xs">
            {["Present", "Late", "Absent", "Half day", "On Leave", "Holiday", "Weekly off"].map((status) => (
              <li key={status} className={`rounded-full px-2 py-1 font-semibold ${badge(status)}`}>
                {status}
              </li>
            ))}
          </ul>
        </section>
        <section className="min-w-0 rounded-2xl bg-white p-4 shadow-sm">
          <h2 className="mb-3 font-semibold text-[#0F3A5A]">This month</h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <caption className="sr-only">Attendance for the selected month</caption>
              <thead className="text-[#0F3A5A]">
                <tr>
                  {["Date", "Status", "In", "Out"].map((heading) => (
                    <th key={heading} scope="col" className="px-2 py-2">
                      {heading}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {calendar.data?.days?.map((day) => {
                  const outDay = karachiDay(day.check_out_at);
                  const overnight = day.check_out_at && outDay && outDay !== day.date;
                  return (
                    <tr key={day.date} className="border-t border-slate-100">
                      <td className="px-2 py-2">{formatDate(day.date)}</td>
                      <td className="px-2 py-2">
                        <span className={`rounded-full px-2 py-1 text-xs font-semibold ${badge(day.status)}`}>{day.status}</span>
                      </td>
                      <td className="px-2 py-2">{formatClock(day.check_in_at)}</td>
                      <td className="px-2 py-2">{overnight ? formatWhen(day.check_out_at) : formatClock(day.check_out_at)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
      </div>
    </div>
  );
}
