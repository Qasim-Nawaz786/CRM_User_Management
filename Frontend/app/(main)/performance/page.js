"use client";

import { useState } from "react";
import { useSession } from "@/components/Session";
import { Button, Empty, Field, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { monthValue } from "@/lib/format";
import { queryString, useResource } from "@/lib/useResource";

export default function PerformancePage() {
  const { user } = useSession();
  const [month, setMonth] = useState(monthValue());
  const [teamId, setTeamId] = useState("");
  const [employeeId, setEmployeeId] = useState("");
  const [applied, setApplied] = useState({ month: monthValue(), team_id: "", employee_id: "" });
  const [drafts, setDrafts] = useState({});
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const report = useResource(user ? `/api/performance${queryString(applied)}` : "", Boolean(user));
  const filtersReady = Boolean(report.data);
  const teams = useResource(user?.role === "CEO" && filtersReady ? "/api/teams" : "", Boolean(user?.role === "CEO" && filtersReady));
  const people = useResource(
    user && user.role !== "User" && filtersReady ? "/api/employees?status=Active&page_size=100" : "",
    Boolean(user && user.role !== "User" && filtersReady),
  );

  function draftFor(row) {
    return drafts[row.employee_id] || { rating: row.rating || 3, feedback: row.feedback || "", version: row.version };
  }

  async function save(row) {
    const draft = draftFor(row);
    setError("");
    setMessage("");
    try {
      const saved = await api("/api/performance", {
        method: "PUT",
        body: {
          employee_id: row.employee_id,
          month,
          rating: Number(draft.rating),
          feedback: draft.feedback,
          version: draft.version,
        },
      });
      setDrafts((current) => ({ ...current, [row.employee_id]: { ...draft, version: saved.version } }));
      setMessage("Performance saved.");
      report.reload();
    } catch (err) {
      setError(err.message);
      if (err.data?.record) {
        setDrafts((current) => ({
          ...current,
          [row.employee_id]: { rating: err.data.record.rating, feedback: err.data.record.feedback, version: err.data.record.version },
        }));
      }
      report.reload();
    }
  }

  return (
    <div className="grid gap-4">
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Performance</h1>
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 shadow-sm sm:grid-cols-2 xl:grid-cols-3" onSubmit={(event) => { event.preventDefault(); setApplied({ month, team_id: teamId, employee_id: employeeId }); }}>
        <Field id="month" label="Month"><input id="month" type="month" className={control} value={month} onChange={(event) => setMonth(event.target.value)} /></Field>
        {user?.role === "CEO" ? (
          <Field id="team" label="Team">
            <select id="team" className={control} value={teamId} onChange={(event) => setTeamId(event.target.value)}>
              <option value="">All teams</option>
              {teams.data?.items?.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
            </select>
          </Field>
        ) : null}
        {user?.role !== "User" ? (
          <Field id="employee" label="Employee">
            <select id="employee" className={control} value={employeeId} onChange={(event) => setEmployeeId(event.target.value)}>
              <option value="">All employees</option>
              {people.data?.items?.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}
            </select>
          </Field>
        ) : null}
        <FormActions><Button type="submit">Apply</Button></FormActions>
      </form>
      <Notice>{error}</Notice>
      <Notice tone="success">{message}</Notice>
      {report.data ? <p className="text-sm text-slate-600">{report.data.rule} {report.data.attendance_rule}</p> : null}
      {report.loading ? <p aria-busy="true">Loading performance…</p> : null}
      <Notice>{report.error}</Notice>
      {report.data && !report.data.items.length ? <Empty>No employees match these filters.</Empty> : null}
      <div className="grid gap-3">
        {report.data?.items?.map((row) => {
          const draft = draftFor(row);
          const canRate = user && user.role !== "User" && user.id !== row.employee_id;
          return (
            <article key={row.employee_id} className="grid gap-2 rounded-2xl bg-white p-4 text-sm shadow-sm">
              <h2 className="font-semibold text-[#0F3A5A]">{row.employee_name} · {row.team_name || "No team"}</h2>
              <p>Attendance {row.attendance_percentage ?? "—"}% · Tasks {row.tasks_completed}/{row.tasks_total} · {row.rating_label}</p>
              {canRate ? (
                <div className="grid min-w-0 gap-3 sm:grid-cols-2">
                  <label className="grid min-w-0 gap-1">Rating
                    <select className={control} value={draft.rating} onChange={(event) => setDrafts({ ...drafts, [row.employee_id]: { ...draft, rating: event.target.value } })}>
                      {[1, 2, 3, 4, 5].map((rating) => <option key={rating} value={rating}>{rating}</option>)}
                    </select>
                  </label>
                  <label className="grid min-w-0 gap-1 sm:col-span-2">Feedback
                    <textarea className={control} value={draft.feedback} onChange={(event) => setDrafts({ ...drafts, [row.employee_id]: { ...draft, feedback: event.target.value } })} />
                  </label>
                  <FormActions><Button type="button" onClick={() => save(row)}>Save</Button></FormActions>
                </div>
              ) : <p>{row.feedback || "No feedback yet."}</p>}
            </article>
          );
        })}
      </div>
    </div>
  );
}
