"use client";

import { useState } from "react";
import { useSession } from "@/components/Session";
import { Button, Field, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/useResource";

export default function DelegationPage() {
  const { user } = useSession();
  const access = useResource(user?.capabilities?.delegate ? `/api/employees/${user.id}/access` : "", Boolean(user?.capabilities?.delegate));
  const people = useResource(user?.capabilities?.delegate ? "/api/attendance/today?page_size=100" : "", Boolean(user?.capabilities?.delegate));
  const [employeeId, setEmployeeId] = useState("");
  const [action, setAction] = useState("attendance.view_department");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const choices = (access.data?.items || []).filter((row) => row.can_delegate);

  async function grant(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      await api("/api/access/delegate", { method: "POST", body: { employee_id: employeeId, action } });
      setMessage("Permission granted for this department.");
    } catch (err) {
      setError(err.message);
    }
  }

  if (user && !user.capabilities?.delegate) return <Notice>You do not have anything to delegate.</Notice>;

  return (
    <div className="grid gap-4">
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Delegate access</h1>
      <p className="text-sm text-slate-600">Grants apply only to active members of your department.</p>
      <Notice>{error || access.error}</Notice>
      <Notice tone="success">{message}</Notice>
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 shadow-sm sm:grid-cols-2" onSubmit={grant}>
        <Field id="delegate-person" label="Department member">
          <select id="delegate-person" className={control} required value={employeeId} onChange={(event) => setEmployeeId(event.target.value)}>
            <option value="">Choose a person</option>
            {people.data?.items
              ?.filter((item) => item.employee_id !== user?.id)
              .map((item) => (
                <option key={item.employee_id} value={item.employee_id}>{item.name}</option>
              ))}
          </select>
        </Field>
        <Field id="delegate-action" label="Action">
          <select id="delegate-action" className={control} value={action} onChange={(event) => setAction(event.target.value)}>
            {choices.map((row) => (
              <option key={row.action} value={row.action}>{row.label}</option>
            ))}
          </select>
        </Field>
        <FormActions><Button type="submit">Grant</Button></FormActions>
      </form>
    </div>
  );
}
