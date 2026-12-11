"use client";

import Link from "next/link";
import { useState } from "react";
import { Notice, Panel, StatusPill } from "@/components/ui";
import { useSession } from "@/components/Session";
import { api } from "@/lib/api";
import { formatDate, formatWhen } from "@/lib/format";
import { useResource } from "@/lib/useResource";

export default function DashboardPage() {
  const { user } = useSession();
  const { data, error, loading, reload } = useResource("/api/dashboard", Boolean(user));
  const [message, setMessage] = useState("");
  const [actionError, setActionError] = useState("");

  async function punch(path) {
    setActionError("");
    setMessage("");
    try {
      const result = await api(path, { method: "POST" });
      setMessage(result.message);
      reload();
    } catch (err) {
      setActionError(err.message);
    }
  }

  if (loading) return <p aria-busy="true">Loading dashboard…</p>;
  if (error) return <Notice>{error}</Notice>;
  const attendance = data.my_attendance;

  return (
    <div className="grid gap-5">
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Dashboard</h1>
      <Notice>{actionError}</Notice>
      <Notice tone="success">{message}</Notice>
      {data.cards?.length ? (
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {data.cards.map((card) => (
            <Link key={card.key} href={card.href} className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm hover:border-[#E31E24]">
              <p className="text-sm text-slate-600">{card.label}</p>
              <p className="mt-2 text-3xl font-bold text-[#0F3A5A]">{card.count}</p>
            </Link>
          ))}
        </div>
      ) : null}
      {data.company_snapshot ? (
        <Panel title="Company snapshot">
          <p>{data.company_snapshot.text}</p>
        </Panel>
      ) : null}
      {data.departments?.items ? (
        <Panel title="Department overview">
          <div className="min-w-0 overflow-x-auto">
            <table className="w-full min-w-[640px] text-left text-sm">
              <caption className="sr-only">Departments today</caption>
              <thead className="text-[#0F3A5A]">
                <tr>
                  {["Department", "Manager", "Active members", "Present today", "On leave today", "Overdue tasks"].map((heading) => (
                    <th key={heading} scope="col" className="px-2 py-2">{heading}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {data.departments.items.map((department) => (
                  <tr key={department.id} className="border-t border-slate-100">
                    <td className="px-2 py-2"><Link className="font-semibold text-[#E31E24]" href={`/departments/${department.id}`}>{department.name}</Link></td>
                    <td className="px-2 py-2">{department.manager_name || "—"}</td>
                    <td className="px-2 py-2">{department.active_members}</td>
                    <td className="px-2 py-2">{department.present_today}</td>
                    <td className="px-2 py-2">{department.on_leave_today}</td>
                    <td className="px-2 py-2">{department.overdue_tasks}</td>
                  </tr>
                ))}
                <tr className="border-t border-slate-100">
                  <td className="px-2 py-2 font-semibold text-[#0F3A5A]">No department</td>
                  <td className="px-2 py-2">—</td>
                  <td className="px-2 py-2">{data.departments.unassigned.active_members}</td>
                  <td className="px-2 py-2">{data.departments.unassigned.present_today}</td>
                  <td className="px-2 py-2">{data.departments.unassigned.on_leave_today}</td>
                  <td className="px-2 py-2">{data.departments.unassigned.overdue_tasks}</td>
                </tr>
              </tbody>
            </table>
          </div>
        </Panel>
      ) : null}
      {data.company_month ? (
        <Panel title={`This month · ${data.company_month.label}`}>
          <div className="grid gap-2 text-sm sm:grid-cols-3">
            <p>Completed tasks: {data.company_month.tasks_completed} of {data.company_month.tasks_total}</p>
            <p>{data.company_month.interviews_label}: {data.company_month.interviews_scheduled}</p>
            <p>
              Attendance: {data.company_month.attendance_percentage ?? "—"}%
              {" "}({data.company_month.attendance_attended} of {data.company_month.attendance_denominator} counted days)
            </p>
          </div>
        </Panel>
      ) : null}
      <div className="grid gap-5 lg:grid-cols-2">
        <Panel title="Today's attendance">
          {attendance ? (
            <div className="grid gap-3">
              <p>
                {formatDate(attendance.shift_date)} · {attendance.shift} · <StatusPill value={attendance.status} />
                {attendance.open ? " · Missing checkout" : ""}
              </p>
              <p className="text-sm text-slate-600">Check in {formatWhen(attendance.check_in_at)} · Check out {formatWhen(attendance.check_out_at)}</p>
              <div className="flex gap-2">
                <button className="rounded-lg bg-[#E31E24] px-4 py-2 text-sm font-semibold text-white" onClick={() => punch("/api/attendance/check-in")}>Check in</button>
                <button className="rounded-lg bg-[#0F3A5A] px-4 py-2 text-sm font-semibold text-white" onClick={() => punch("/api/attendance/check-out")}>Check out</button>
              </div>
            </div>
          ) : (
            <p className="text-sm text-slate-600">No attendance record for today.</p>
          )}
        </Panel>
        <Panel title="Announcements">
          <ul className="grid gap-3">
            {data.announcements?.length ? data.announcements.map((item) => (
              <li key={item.id}>
                <p className="font-semibold text-[#0F3A5A]">{item.title}</p>
                <p className="text-sm text-slate-600">{item.body}</p>
              </li>
            )) : <li className="text-sm text-slate-600">No announcements for you.</li>}
          </ul>
        </Panel>
        <Panel title="My tasks">
          <ul className="grid gap-2">
            {data.my_tasks?.length ? data.my_tasks.map((task) => (
              <li key={task.id} className="flex items-center justify-between gap-3 text-sm">
                <span>{task.title}</span>
                <StatusPill value={task.status} overdue={task.overdue} />
              </li>
            )) : <li className="text-sm text-slate-600">No unfinished tasks.</li>}
          </ul>
          <Link className="mt-3 inline-block text-sm font-semibold text-[#E31E24]" href="/tasks">View tasks</Link>
        </Panel>
        <Panel title="My month">
          {data.my_performance ? (
            <div className="grid gap-1 text-sm">
              <p>Attendance: {data.my_performance.attendance_percentage ?? "—"}%</p>
              <p>Tasks: {data.my_performance.tasks_completed} / {data.my_performance.tasks_total}</p>
              <p>Rating: {data.my_performance.rating_label}</p>
              <p className="text-slate-600">{data.task_rule}</p>
            </div>
          ) : <p className="text-sm text-slate-600">Performance is not available yet.</p>}
        </Panel>
      </div>
    </div>
  );
}
