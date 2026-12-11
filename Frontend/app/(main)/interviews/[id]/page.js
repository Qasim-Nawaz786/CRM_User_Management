"use client";

import { useState } from "react";
import { useParams } from "next/navigation";
import { useSession } from "@/components/Session";
import { Button, Field, FormActions, Notice, control } from "@/components/ui";
import { api, downloadFile } from "@/lib/api";
import { formatWhen } from "@/lib/format";
import { useResource } from "@/lib/useResource";

export default function InterviewDetailPage() {
  const { id } = useParams();
  const { user } = useSession();
  const record = useResource(user ? `/api/candidates/${id}` : "", Boolean(user));
  const [draft, setDraft] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const candidate = record.data;
  const form = draft || (candidate ? { status: candidate.status, joining: candidate.joining, remarks: candidate.remarks } : null);

  async function save(event) {
    event.preventDefault();
    setError("");
    try {
      await api(`/api/candidates/${id}`, { method: "PATCH", body: form });
      setMessage("Candidate updated.");
      record.reload();
    } catch (err) {
      setError(err.message);
    }
  }

  async function upload(event) {
    const file = event.target.files?.[0];
    if (!file) return;
    const body = new FormData();
    body.set("file", file);
    try {
      await api(`/api/candidates/${id}/cv`, { method: "POST", body });
      setMessage("CV saved.");
    } catch (err) {
      setError(err.message);
    }
  }

  if (record.loading) return <p aria-busy="true">Loading candidate…</p>;
  if (record.error) return <Notice>{record.error}</Notice>;
  if (!candidate || !form) return null;

  return (
    <form className="grid max-w-2xl gap-3 rounded-2xl bg-white p-5" onSubmit={save}>
      <h1 className="text-2xl font-bold text-[#0F3A5A]">{candidate.name}</h1>
      <p className="text-sm text-slate-600">{candidate.position} · {candidate.team_name} · {candidate.email} · {candidate.phone}</p>
      <p className="text-sm">Interview: {formatWhen(candidate.interview_at)}</p>
      <Notice>{error}</Notice>
      <Notice tone="success">{message}</Notice>
      <Field id="status" label="Interview status">
        <select id="status" className={control} value={form.status} onChange={(event) => setDraft({ ...form, status: event.target.value })}>
          <option>Scheduled</option><option>Selected</option><option>Rejected</option><option>On Hold</option>
        </select>
      </Field>
      <Field id="joining" label="Joining">
        <select id="joining" className={control} value={form.joining} onChange={(event) => setDraft({ ...form, joining: event.target.value })}>
          <option>Not Joined</option><option>Joined</option>
        </select>
      </Field>
      <Field id="remarks" label="Remarks"><textarea id="remarks" className={control} value={form.remarks} onChange={(event) => setDraft({ ...form, remarks: event.target.value })} /></Field>
      <Field id="cv" label="CV"><input id="cv" type="file" accept=".pdf,.doc,.docx,application/pdf" onChange={upload} /></Field>
      <div className="flex gap-2">
        <FormActions>
          <Button type="button" tone="quiet" onClick={() => downloadFile(`/api/candidates/${id}/cv`).catch((err) => setError(err.message))}>Download CV</Button>
          <Button type="submit">Save</Button>
        </FormActions>
      </div>
    </form>
  );
}
