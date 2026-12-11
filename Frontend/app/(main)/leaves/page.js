"use client";

import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import Pager from "@/components/Pager";
import { useSession } from "@/components/Session";
import { Button, Empty, Field, FormActions, Notice, Panel, control } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatWhen } from "@/lib/format";
import { queryString, useResource } from "@/lib/useResource";

function LeavesContent() {
  const { user } = useSession();
  const params = useSearchParams();
  const [status, setStatus] = useState(params.get("status") || "");
  const [page, setPage] = useState(1);
  const [form, setForm] = useState({ leave_type: "Annual", start_date: "", end_date: "", reason: "" });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [fields, setFields] = useState({});
  const list = useResource(user ? `/api/leaves${queryString({ status, page, page_size: 20 })}` : "", Boolean(user));

  async function submit(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      await api("/api/leaves", { method: "POST", body: form });
      setMessage("Leave request sent.");
      setForm({ ...form, reason: "", start_date: "", end_date: "" });
      list.reload();
    } catch (err) {
      setError(err.message);
      setFields(err.fields || {});
    }
  }

  async function decide(id, decision) {
    setError("");
    try {
      await api(`/api/leaves/${id}/decision`, { method: "POST", body: { decision } });
      setMessage(`Leave ${decision.toLowerCase()}.`);
      list.reload();
    } catch (err) {
      setError(err.message);
      list.reload();
    }
  }

  return (
    <div className="grid gap-5">
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Leave</h1>
      <Notice>{error}</Notice>
      <Notice tone="success">{message}</Notice>
      <Panel title="Request leave">
        <form className="grid gap-3 md:grid-cols-2" onSubmit={submit}>
          <Field id="leave_type" label="Type">
            <select id="leave_type" className={control} value={form.leave_type} onChange={(event) => setForm({ ...form, leave_type: event.target.value })}>
              <option>Annual</option><option>Sick</option><option>Unpaid</option><option>Other</option>
            </select>
          </Field>
          <Field id="start_date" label="Start date" error={fields.start_date}><input id="start_date" type="date" className={control} required value={form.start_date} onChange={(event) => setForm({ ...form, start_date: event.target.value })} /></Field>
          <Field id="end_date" label="End date" error={fields.end_date}><input id="end_date" type="date" className={control} required value={form.end_date} onChange={(event) => setForm({ ...form, end_date: event.target.value })} /></Field>
          <Field id="reason" label="Reason" error={fields.reason}><textarea id="reason" className={control} required value={form.reason} onChange={(event) => setForm({ ...form, reason: event.target.value })} /></Field>
          <FormActions><Button type="submit">Submit request</Button></FormActions>
        </form>
      </Panel>
      <Panel title="Requests">
        <Field id="status" label="Status">
          <select id="status" className={control} value={status} onChange={(event) => { setStatus(event.target.value); setPage(1); }}>
            <option value="">All</option><option>Pending</option><option>Approved</option><option>Rejected</option>
          </select>
        </Field>
        {list.loading ? <p aria-busy="true">Loading leave…</p> : null}
        <Notice>{list.error}</Notice>
        {list.data && !list.data.items.length ? <Empty>No leave requests match this filter.</Empty> : null}
        <ul className="mt-4 grid gap-3">
          {list.data?.items?.map((item) => (
            <li key={item.id} className="rounded-xl border border-slate-200 p-3 text-sm">
              <p className="font-semibold text-[#0F3A5A]">{item.employee_name} · {item.leave_type} · {item.status}</p>
              <p>{formatDate(item.start_date)} to {formatDate(item.end_date)}</p>
              <p>{item.reason}</p>
              {item.decided_by_name ? <p className="text-slate-600">{item.status} by {item.decided_by_name} · {formatWhen(item.decided_at)}</p> : null}
              {item.status === "Pending" && user?.role !== "User" && user?.id !== item.employee_id ? (
                <div className="mt-2 flex gap-2">
                  <Button type="button" onClick={() => decide(item.id, "Approved")}>Approve</Button>
                  <Button type="button" tone="quiet" onClick={() => decide(item.id, "Rejected")}>Reject</Button>
                </div>
              ) : null}
            </li>
          ))}
        </ul>
        {list.data ? <Pager page={list.data.page} pageSize={list.data.page_size} total={list.data.total} onPage={setPage} /> : null}
      </Panel>
    </div>
  );
}

export default function LeavesPage() {
  return <Suspense fallback={<p>Loading leave…</p>}><LeavesContent /></Suspense>;
}
