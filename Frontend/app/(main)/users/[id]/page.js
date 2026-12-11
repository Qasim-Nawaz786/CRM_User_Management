"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { useSession } from "@/components/Session";
import Avatar from "@/components/Avatar";
import { Button, Empty, Field, FormActions, Notice, Panel, control, fileControl } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatMoney, monthValue } from "@/lib/format";
import { employeeLookupPath, isEmployeeId, profileHref } from "@/lib/profilePath";
import { useResource } from "@/lib/useResource";

export default function UserDetailPage() {
  const params = useParams();
  const router = useRouter();
  const key = String(params.id || "");
  const { user } = useSession();
  const [month, setMonth] = useState(monthValue());
  const person = useResource(user ? employeeLookupPath(key) : "", Boolean(user));
  const recordId = person.data?.id || (isEmployeeId(key) ? key : "");
  const summary = useResource(user && recordId ? `/api/employees/${recordId}/summary?month=${month}` : "", Boolean(user && recordId));
  const [form, setForm] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const [invitePending, setInvitePending] = useState(false);
  const [photoVersion, setPhotoVersion] = useState(0);

  const record = person.data;
  const draft = form || (record ? { phone: record.phone, role: record.role, team_id: record.team_id || "", shift: record.shift, status: record.status, name: record.name } : null);

  useEffect(() => {
    if (record?.slug && isEmployeeId(key)) router.replace(profileHref(record));
  }, [record, key, router]);

  async function save(event) {
    event.preventDefault();
    setPending(true);
    setError("");
    setMessage("");
    try {
      const body = canEditRole
        ? { ...draft, team_id: draft.role === "CEO" ? null : draft.team_id }
        : { ...(canEditName ? { name: draft.name } : {}), ...(canEditContact ? { phone: draft.phone } : {}) };
      await api(`/api/employees/${record.id}`, { method: "PATCH", body });
      setMessage("Profile saved.");
      person.reload();
    } catch (err) {
      setError(err.message);
    } finally {
      setPending(false);
    }
  }

  async function sendInvite() {
    setError("");
    setMessage("");
    setInvitePending(true);
    try {
      const result = await api(`/api/employees/${record.id}/invite`, { method: "POST" });
      setMessage(result.message || "Invitation sent.");
    } catch (err) {
      setError(err.message);
    } finally {
      setInvitePending(false);
    }
  }

  async function upload(event) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    const body = new FormData();
    body.set("file", file);
    setError("");
    try {
      await api(`/api/employees/${record.id}/photo`, { method: "POST", body });
      setPhotoVersion((value) => value + 1);
      setMessage("Photo saved.");
    } catch (err) {
      setError(err.message);
    }
  }

  if (person.loading) return <p aria-busy="true">Loading profile…</p>;
  if (person.error) return <Notice>{person.error}</Notice>;
  if (!record || !draft) return null;
  const sameDepartment = Boolean(user.team_id && record.team_id && user.team_id === record.team_id);
  const canEditRole = user.role === "CEO" && user.id !== record.id;
  const canEditName = canEditRole || (user.capabilities?.edit_name && sameDepartment && user.id !== record.id);
  const canEditContact = user.id === record.id || canEditRole || (user.capabilities?.edit_contact && sameDepartment);
  const canRemove = user.id !== record.id && record.role !== "CEO" && (canEditRole || (user.capabilities?.remove_member && sameDepartment));
  const canEditSelf = canEditContact || canEditName || canEditRole;

  const canUploadPhoto = user.id === record.id || user.role === "CEO";

  return (
    <div className="grid gap-5 lg:grid-cols-[minmax(0,28rem)_minmax(0,1fr)]">
      <Panel>
        <div className="flex min-w-0 items-center gap-4">
          <Avatar personId={record.id} name={record.name} version={photoVersion} />
          <div className="min-w-0">
            <h2 className="truncate text-lg font-semibold text-[#0F3A5A]">{record.name}</h2>
            <p className="truncate text-sm text-slate-600">{record.email}</p>
            <p className="mt-1 text-sm">{record.role} · {record.team_name || "No department"} · {record.shift}</p>
          </div>
        </div>
        {user.role === "CEO" && user.id !== record.id ? <Link className="mt-3 inline-block text-sm font-semibold text-[#E31E24]" href={profileHref(record, "/access")}>Manage access</Link> : null}
        {(user.role === "CEO" || user.capabilities?.invite) && user.id !== record.id && record.status === "Active" && (user.role === "CEO" || sameDepartment) ? (
          <button type="button" className="mt-3 block text-sm font-semibold text-[#0F3A5A]" disabled={invitePending} onClick={sendInvite}>
            {invitePending ? "Sending invitation…" : "Send sign-in invitation"}
          </button>
        ) : null}
        <p className="mt-1 text-sm">Joined {formatDate(record.joining_date)} · {record.status}</p>
        {canEditSelf || canUploadPhoto ? <form className="mt-4 grid min-w-0 gap-3" onSubmit={save}>
          <Notice>{error}</Notice>
          <Notice tone="success">{message}</Notice>
          {canEditContact ? <Field id="phone" label="Phone number"><input id="phone" className={control} inputMode="tel" autoComplete="tel" value={draft.phone} onChange={(event) => setForm({ ...draft, phone: event.target.value })} /></Field> : null}
          {canEditName && !canEditRole ? <Field id="name" label="Name"><input id="name" className={control} value={draft.name} onChange={(event) => setForm({ ...draft, name: event.target.value })} /></Field> : null}
          {canEditRole ? (
            <>
              <Field id="name" label="Name"><input id="name" className={control} value={draft.name} onChange={(event) => setForm({ ...draft, name: event.target.value })} /></Field>
              <Field id="role" label="Role">
                <select id="role" className={control} value={draft.role} onChange={(event) => setForm({ ...draft, role: event.target.value })}>
                  <option>User</option><option>Manager</option><option>CEO</option>
                </select>
              </Field>
              <Field id="shift" label="Shift">
                <select id="shift" className={control} value={draft.shift} onChange={(event) => setForm({ ...draft, shift: event.target.value })}>
                  <option>Morning</option><option>Evening</option><option>Night</option>
                </select>
              </Field>
              <Field id="status" label="Status">
                <select id="status" className={control} value={draft.status} onChange={(event) => setForm({ ...draft, status: event.target.value })}>
                  <option>Active</option><option>Inactive</option>
                </select>
              </Field>
            </>
          ) : null}
          {canUploadPhoto ? <Field id="photo" label="Profile photo"><input id="photo" className={fileControl} type="file" accept="image/png,image/jpeg,image/webp" onChange={upload} /></Field> : null}
          {canEditSelf ? (
            <FormActions>
              {canRemove ? (
                <Button
                  type="button"
                  tone="quiet"
                  onClick={async () => {
                    setError("");
                    try {
                      await api(`/api/employees/${record.id}`, { method: "PATCH", body: user.role === "CEO" ? { team_id: null, role: "User" } : { team_id: null } });
                      setMessage("Removed from the department. The account and history are unchanged.");
                      person.reload();
                    } catch (err) {
                      setError(err.message);
                    }
                  }}
                >
                  Remove from department
                </Button>
              ) : null}
              <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save profile"}</Button>
            </FormActions>
          ) : null}
        </form> : null}
      </Panel>
      <Panel title="Monthly summary" action={<input aria-label="Month" className={control} type="month" value={month} onChange={(event) => setMonth(event.target.value)} />}>
        {summary.loading ? <p>Loading summary…</p> : null}
        <Notice>{summary.error}</Notice>
        {summary.data ? (
          <div className="grid gap-2 text-sm">
            <p>Attendance: {summary.data.attendance_percentage ?? "—"}%</p>
            <p>Leave days: {summary.data.leave_days}</p>
            <p>Tasks: {summary.data.tasks_completed} / {summary.data.tasks_total}</p>
            <p>Performance: {summary.data.performance.rating_label}</p>
            <p>{summary.data.performance.feedback || "No feedback yet."}</p>
            <p className="text-slate-600">{summary.data.task_rule}</p>
            {"salary" in summary.data ? (
              summary.data.salary ? <p>Net salary: {formatMoney(summary.data.salary.net_salary)}</p> : <Empty>No salary record for this month.</Empty>
            ) : <p className="text-slate-600">Salary is hidden on this profile.</p>}
          </div>
        ) : null}
      </Panel>
    </div>
  );
}
