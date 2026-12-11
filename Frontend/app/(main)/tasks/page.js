"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import Pager from "@/components/Pager";
import { useSession } from "@/components/Session";
import { Button, Empty, Field, FormActions, Notice, StatusPill, control } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import { queryString, useResource } from "@/lib/useResource";

function TasksContent() {
  const { user } = useSession();
  const params = useSearchParams();
  const [filters, setFilters] = useState({
    search: "",
    status: params.get("status") || "",
    priority: "",
    overdue: "",
    page: 1,
  });
  const [applied, setApplied] = useState(filters);
  const list = useResource(
    user ? `/api/tasks${queryString({ ...applied, overdue: applied.overdue === "yes", page_size: 20 })}` : "",
    Boolean(user),
  );

  async function updateStatus(id, status) {
    await api(`/api/tasks/${id}/status`, { method: "PATCH", body: { status } });
    list.reload();
  }

  return (
    <div className="grid gap-4">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-[#0F3A5A]">Tasks</h1>
        {user?.role !== "User" ? <Link className="rounded-lg bg-[#E31E24] px-4 py-2 text-sm font-semibold text-white" href="/tasks/new">New task</Link> : null}
      </div>
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 shadow-sm sm:grid-cols-2 xl:grid-cols-3" onSubmit={(event) => { event.preventDefault(); setApplied({ ...filters, page: 1 }); }}>
        <Field id="search" label="Search"><input id="search" className={control} value={filters.search} onChange={(event) => setFilters({ ...filters, search: event.target.value })} /></Field>
        <Field id="status" label="Status">
          <select id="status" className={control} value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value })}>
            <option value="">All</option><option value="unfinished">Unfinished</option><option>Pending</option><option>In Progress</option><option>Done</option>
          </select>
        </Field>
        <Field id="priority" label="Priority">
          <select id="priority" className={control} value={filters.priority} onChange={(event) => setFilters({ ...filters, priority: event.target.value })}>
            <option value="">All</option><option>Low</option><option>Medium</option><option>High</option>
          </select>
        </Field>
        <Field id="overdue" label="Overdue">
          <select id="overdue" className={control} value={filters.overdue} onChange={(event) => setFilters({ ...filters, overdue: event.target.value })}>
            <option value="">All</option><option value="yes">Overdue only</option>
          </select>
        </Field>
        <FormActions><Button type="submit">Apply</Button></FormActions>
      </form>
      {list.data?.rule ? <p className="text-sm text-slate-600">{list.data.rule}</p> : null}
      {list.loading ? <p aria-busy="true">Loading tasks…</p> : null}
      <Notice>{list.error}</Notice>
      {list.data && !list.data.items.length ? <Empty>No tasks match these filters.</Empty> : null}
      {list.data?.items?.length ? (
        <div className="min-w-0 overflow-x-auto rounded-2xl bg-white">
          <table className="w-full min-w-[760px] text-left text-sm">
            <caption className="sr-only">Tasks</caption>
            <thead className="bg-slate-50"><tr>{["Title", "Assignee", "Deadline", "Priority", "Status", "Update"].map((heading) => <th key={heading} className="px-3 py-2" scope="col">{heading}</th>)}</tr></thead>
            <tbody>
              {list.data.items.map((task) => (
                <tr key={task.id} className={`border-t border-slate-100 ${task.overdue ? "bg-red-50" : ""}`}>
                  <td className="px-3 py-2">{task.title}</td>
                  <td className="px-3 py-2">{task.assignee_name}</td>
                  <td className="px-3 py-2">{formatDate(task.deadline)}</td>
                  <td className="px-3 py-2">{task.priority}</td>
                  <td className="px-3 py-2"><StatusPill value={task.status} overdue={task.overdue} /></td>
                  <td className="px-3 py-2">
                    <select aria-label={`Status for ${task.title}`} className={control} value={task.status} onChange={(event) => updateStatus(task.id, event.target.value)}>
                      <option>Pending</option><option>In Progress</option><option>Done</option>
                    </select>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? <Pager page={list.data.page} pageSize={list.data.page_size} total={list.data.total} onPage={(page) => { const next = { ...applied, page }; setApplied(next); setFilters(next); }} /> : null}
    </div>
  );
}

export default function TasksPage() {
  return <Suspense fallback={<p>Loading tasks…</p>}><TasksContent /></Suspense>;
}
