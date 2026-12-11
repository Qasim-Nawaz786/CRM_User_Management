"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "@/components/Session";
import { Button, Field, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/useResource";

export default function NewInterviewPage() {
  const { user } = useSession();
  const router = useRouter();
  const teams = useResource("/api/teams", Boolean(user));
  const [form, setForm] = useState({ name: "", phone: "", email: "", position: "", team_id: "", interview_at: "", status: "Scheduled", joining: "Not Joined", remarks: "" });
  const [error, setError] = useState("");
  const [fields, setFields] = useState({});

  function set(key, value) {
    setForm((current) => ({ ...current, [key]: value }));
  }

  async function submit(event) {
    event.preventDefault();
    setError("");
    try {
      const created = await api("/api/candidates", {
        method: "POST",
        body: { ...form, interview_at: form.interview_at ? new Date(form.interview_at).toISOString() : null },
      });
      router.push(`/interviews/${created.id}`);
    } catch (err) {
      setError(err.message);
      setFields(err.fields || {});
    }
  }

  return (
    <form className="grid max-w-2xl gap-3 rounded-2xl bg-white p-5" onSubmit={submit}>
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Add candidate</h1>
      <Notice>{error}</Notice>
      <Field id="name" label="Name" error={fields.name}><input id="name" className={control} required value={form.name} onChange={(event) => set("name", event.target.value)} /></Field>
      <Field id="phone" label="Phone" error={fields.phone}><input id="phone" className={control} required value={form.phone} onChange={(event) => set("phone", event.target.value)} /></Field>
      <Field id="email" label="Email" error={fields.email}><input id="email" type="email" className={control} required value={form.email} onChange={(event) => set("email", event.target.value)} /></Field>
      <Field id="position" label="Position"><input id="position" className={control} required value={form.position} onChange={(event) => set("position", event.target.value)} /></Field>
      <Field id="team_id" label="Hiring team" error={fields.team_id}>
        <select id="team_id" className={control} required value={form.team_id} onChange={(event) => set("team_id", event.target.value)}>
          <option value="">Choose a team</option>
          {teams.data?.items?.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
        </select>
      </Field>
      <Field id="interview_at" label="Interview date and time"><input id="interview_at" type="datetime-local" className={control} value={form.interview_at} onChange={(event) => set("interview_at", event.target.value)} /></Field>
      <FormActions><Button type="submit">Save candidate</Button></FormActions>
    </form>
  );
}
