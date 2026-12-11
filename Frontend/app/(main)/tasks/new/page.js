"use client";

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "@/components/Session";
import { Button, Field, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/useResource";

export default function NewTaskPage() {
  const { user } = useSession();
  const router = useRouter();
  const people = useResource(user && user.role !== "User" ? "/api/employees?status=Active&page_size=100" : "", Boolean(user));
  const [form, setForm] = useState({ title: "", assignee_id: "", deadline: "", priority: "Medium", status: "Pending" });
  const [error, setError] = useState("");
  const [fields, setFields] = useState({});

  if (user?.role === "User") return <Notice>You can update your own tasks. A manager assigns new ones.</Notice>;

  async function submit(event) {
    event.preventDefault();
    setError("");
    try {
      await api("/api/tasks", { method: "POST", body: form });
      router.push("/tasks");
    } catch (err) {
      setError(err.message);
      setFields(err.fields || {});
    }
  }

  return (
    <form className="grid max-w-2xl gap-3 rounded-2xl bg-white p-5" onSubmit={submit}>
      <h1 className="text-2xl font-bold text-[#0F3A5A]">New task</h1>
      <Notice>{error}</Notice>
      <Field id="title" label="Title" error={fields.title}><input id="title" className={control} required value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} /></Field>
      <Field id="assignee_id" label="Assignee" error={fields.assignee_id}>
        <select id="assignee_id" className={control} required value={form.assignee_id} onChange={(event) => setForm({ ...form, assignee_id: event.target.value })}>
          <option value="">Choose a person</option>
          {people.data?.items?.filter((person) => person.team_id).map((person) => <option key={person.id} value={person.id}>{person.name} · {person.team_name}</option>)}
        </select>
      </Field>
      <Field id="deadline" label="Deadline"><input id="deadline" type="date" className={control} required value={form.deadline} onChange={(event) => setForm({ ...form, deadline: event.target.value })} /></Field>
      <Field id="priority" label="Priority">
        <select id="priority" className={control} value={form.priority} onChange={(event) => setForm({ ...form, priority: event.target.value })}>
          <option>Low</option><option>Medium</option><option>High</option>
        </select>
      </Field>
      <FormActions><Button type="submit">Create task</Button></FormActions>
    </form>
  );
}
