"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { Button, Field, FormActions, Notice, control } from "@/components/ui";
import { useSession } from "@/components/Session";
import { api } from "@/lib/api";
import { profileHref } from "@/lib/profilePath";
import { useResource } from "@/lib/useResource";

const EMPTY = { name: "", email: "", phone: "", role: "User", team_id: "", joining_date: "", shift: "Morning" };

export default function NewUserPage() {
  const { user } = useSession();
  const router = useRouter();
  const teams = useResource("/api/teams", Boolean(user));
  const [form, setForm] = useState(EMPTY);
  const [error, setError] = useState("");
  const [fields, setFields] = useState({});
  const [pending, setPending] = useState(false);

  function set(key, value) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function submit(event) {
    event.preventDefault();
    setPending(true);
    setError("");
    setFields({});
    try {
      const created = await api("/api/employees", {
        method: "POST",
        body: invited
          ? { ...form, role: "User", team_id: user.team_id }
          : { ...form, team_id: form.role === "CEO" ? null : form.team_id },
      });
      router.push(profileHref(created));
    } catch (err) {
      setError(err.message);
      setFields(err.fields || {});
    } finally {
      setPending(false);
    }
  }

  const invited = user && user.role !== "CEO";
  if (user && user.role !== "CEO" && !user.capabilities?.invite) return <Notice>You cannot invite employees.</Notice>;

  return (
    <form className="grid max-w-2xl gap-4 rounded-2xl bg-white p-5 shadow-sm" onSubmit={submit}>
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Add employee</h1>
      <Notice>{error}</Notice>
      <Field id="name" label="Name" error={fields.name}><input id="name" className={control} required value={form.name} onChange={(event) => set("name", event.target.value)} aria-describedby={fields.name ? "name-error" : undefined} /></Field>
      <Field id="email" label="Email" error={fields.email}><input id="email" type="email" className={control} required value={form.email} onChange={(event) => set("email", event.target.value)} /></Field>
      <Field id="phone" label="Phone" error={fields.phone}><input id="phone" className={control} required value={form.phone} onChange={(event) => set("phone", event.target.value)} /></Field>
      {invited ? <p className="text-sm text-slate-600">This person joins your department as a user.</p> : (
      <Field id="role" label="Role">
        <select id="role" className={control} value={form.role} onChange={(event) => set("role", event.target.value)}>
          <option>User</option><option>Manager</option><option>CEO</option>
        </select>
      </Field>
      )}
      {!invited && form.role !== "CEO" ? (
        <Field id="team_id" label="Department" error={fields.team_id}>
          <select id="team_id" className={control} required value={form.team_id} onChange={(event) => set("team_id", event.target.value)}>
            <option value="">Choose a team</option>
            {teams.data?.items?.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
          </select>
        </Field>
      ) : null}
      <Field id="joining_date" label="Joining date"><input id="joining_date" type="date" className={control} required value={form.joining_date} onChange={(event) => set("joining_date", event.target.value)} /></Field>
      <Field id="shift" label="Shift">
        <select id="shift" className={control} value={form.shift} onChange={(event) => set("shift", event.target.value)}>
          <option>Morning</option><option>Evening</option><option>Night</option>
        </select>
      </Field>
      <FormActions><Button type="submit" disabled={pending}>{pending ? "Saving…" : "Create employee"}</Button></FormActions>
    </form>
  );
}
