"use client";

import { useState } from "react";
import { useParams } from "next/navigation";
import { useSession } from "@/components/Session";
import { Button, Field, FormActions, Notice, Panel, control } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/useResource";

export default function DepartmentPage() {
  const params = useParams();
  const { user } = useSession();
  const detail = useResource(user?.role === "CEO" ? `/api/teams/${params.id}` : "", user?.role === "CEO");
  const people = useResource(user?.role === "CEO" ? "/api/employees?page_size=100" : "", user?.role === "CEO");
  const [invite, setInvite] = useState({ name: "", email: "", phone: "03001234567", shift: "Morning", joining_date: "" });
  const [memberId, setMemberId] = useState("");
  const [managerId, setManagerId] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const department = detail.data?.department;
  const members = detail.data?.members || [];

  async function run(work) {
    setError("");
    setMessage("");
    try {
      await work();
      setMessage("Saved.");
      detail.reload();
      people.reload();
    } catch (err) {
      setError(err.message);
    }
  }

  if (user && user.role !== "CEO") return <Notice>Only the CEO can manage departments.</Notice>;
  if (detail.error) return <Notice>{detail.error}</Notice>;
  if (!department) return <p aria-busy="true">Loading department…</p>;

  return (
    <div className="grid gap-4">
      <div>
        <h1 className="text-2xl font-bold text-[#0F3A5A]">{department.name}</h1>
        <p className="text-sm text-slate-600">
          {department.member_count} active members · Manager {department.manager_name || "not assigned"}
        </p>
      </div>
      <Notice>{error}</Notice>
      <Notice tone="success">{message}</Notice>
      <Panel title="Active members">
        <ul className="grid gap-2 text-sm">
          {members.map((member) => (
            <li key={member.id} className="flex justify-between gap-3 border-b border-slate-100 py-2">
              <span className="font-semibold text-[#0F3A5A]">{member.name}</span>
              <span>{member.role}</span>
            </li>
          ))}
        </ul>
      </Panel>
      <Panel title="Invite a new employee">
        <form
          className="grid gap-3 md:grid-cols-2"
          onSubmit={(event) => {
            event.preventDefault();
            run(() =>
              api("/api/employees", {
                method: "POST",
                body: { ...invite, role: "User", team_id: department.id },
              }),
            );
          }}
        >
          <Field id="invite-name" label="Name"><input id="invite-name" className={control} required value={invite.name} onChange={(event) => setInvite({ ...invite, name: event.target.value })} /></Field>
          <Field id="invite-email" label="Email"><input id="invite-email" type="email" className={control} required value={invite.email} onChange={(event) => setInvite({ ...invite, email: event.target.value })} /></Field>
          <Field id="invite-phone" label="Phone"><input id="invite-phone" className={control} required value={invite.phone} onChange={(event) => setInvite({ ...invite, phone: event.target.value })} /></Field>
          <Field id="invite-shift" label="Shift">
            <select id="invite-shift" className={control} value={invite.shift} onChange={(event) => setInvite({ ...invite, shift: event.target.value })}>
              <option>Morning</option><option>Evening</option><option>Night</option>
            </select>
          </Field>
          <Field id="invite-joined" label="Joining date"><input id="invite-joined" type="date" className={control} required value={invite.joining_date} onChange={(event) => setInvite({ ...invite, joining_date: event.target.value })} /></Field>
          <FormActions><Button type="submit">Invite into this department</Button></FormActions>
        </form>
      </Panel>
      <Panel title="Assign or transfer">
        <form
          className="grid min-w-0 gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            run(() => api(`/api/employees/${memberId}`, { method: "PATCH", body: { team_id: department.id, role: "User" } }));
          }}
        >
          <Field id="member" label="Existing employee">
            <select id="member" className={control} required value={memberId} onChange={(event) => setMemberId(event.target.value)}>
              <option value="">Choose a person</option>
              {people.data?.items?.filter((item) => item.role !== "CEO").map((item) => (
                <option key={item.id} value={item.id}>{item.name} · {item.team_name || "No department"}</option>
              ))}
            </select>
          </Field>
          <FormActions><Button type="submit">Move into this department</Button></FormActions>
        </form>
      </Panel>
      <Panel title="Department manager">
        <form
          className="grid min-w-0 gap-3"
          onSubmit={(event) => {
            event.preventDefault();
            run(() => api(`/api/teams/${department.id}/manager`, { method: "POST", body: { employee_id: managerId } }));
          }}
        >
          <Field id="manager" label="Appoint manager">
            <select id="manager" className={control} required value={managerId} onChange={(event) => setManagerId(event.target.value)}>
              <option value="">Choose a person</option>
              {people.data?.items?.filter((item) => item.role !== "CEO" && item.status === "Active").map((item) => (
                <option key={item.id} value={item.id}>{item.name}</option>
              ))}
            </select>
          </Field>
          <FormActions><Button type="submit">Appoint manager</Button></FormActions>
        </form>
      </Panel>
    </div>
  );
}
