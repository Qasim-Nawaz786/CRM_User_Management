"use client";

import { useState } from "react";
import { useSession } from "@/components/Session";
import { Button, Empty, Field, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { formatWhen } from "@/lib/format";
import { useResource } from "@/lib/useResource";

export default function AnnouncementsPage() {
  const { user } = useSession();
  const [search, setSearch] = useState("");
  const [applied, setApplied] = useState("");
  const [form, setForm] = useState({ title: "", body: "", audience: "Team", team_id: "", client_key: "" });
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const canPublish = Boolean(user?.role === "CEO" || user?.capabilities?.announce);
  const teams = useResource(user?.role === "CEO" ? "/api/teams" : "", user?.role === "CEO");
  const audienceReady = form.audience === "Company" || Boolean(form.team_id || (user?.role !== "CEO" && user?.team_id));
  const previewPath = canPublish && audienceReady
    ? `/api/announcements/preview?audience=${form.audience}&team_id=${encodeURIComponent(form.audience === "Company" ? "" : form.team_id || user?.team_id || "")}`
    : "";
  const preview = useResource(previewPath, canPublish);
  const list = useResource(user ? `/api/announcements?search=${encodeURIComponent(applied)}` : "", Boolean(user));

  async function submit(event) {
    event.preventDefault();
    setError("");
    try {
      const clientKey = form.client_key || crypto.randomUUID();
      setForm((current) => ({ ...current, client_key: clientKey }));
      await api("/api/announcements", {
        method: "POST",
        body: { ...form, client_key: clientKey, team_id: form.audience === "Company" ? null : form.team_id || user.team_id },
      });
      setMessage("Announcement published.");
      setForm({ title: "", body: "", audience: "Team", team_id: "", client_key: "" });
      list.reload();
    } catch (err) {
      setError(err.message);
    }
  }

  return (
    <div className="grid gap-4">
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Announcements</h1>
      <Notice>{error}</Notice>
      <Notice tone="success">{message}</Notice>
      {canPublish ? (
        <form className="grid gap-3 rounded-2xl bg-white p-4" onSubmit={submit}>
          <Field id="title" label="Title"><input id="title" className={control} required value={form.title} onChange={(event) => setForm({ ...form, title: event.target.value })} /></Field>
          <Field id="body" label="Message"><textarea id="body" className={control} required value={form.body} onChange={(event) => setForm({ ...form, body: event.target.value })} /></Field>
          {user?.role === "CEO" ? (
            <Field id="audience" label="Audience">
              <select id="audience" className={control} value={form.audience} onChange={(event) => setForm({ ...form, audience: event.target.value })}>
                <option value="Company">Whole company</option><option value="Team">Department</option>
              </select>
            </Field>
          ) : null}
          {form.audience === "Team" && user?.role === "CEO" ? (
            <Field id="team_id" label="Department">
              <select id="team_id" className={control} required value={form.team_id} onChange={(event) => setForm({ ...form, team_id: event.target.value })}>
                <option value="">Choose a department</option>
                {teams.data?.items?.map((team) => <option key={team.id} value={team.id}>{team.name}</option>)}
              </select>
            </Field>
          ) : null}
          <p className="text-sm font-semibold text-[#0F3A5A]">{preview.data?.label || "Choose an audience"}</p>
          <FormActions><Button type="submit" disabled={preview.loading}>{preview.loading ? "Saving…" : "Publish"}</Button></FormActions>
        </form>
      ) : null}
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 shadow-sm" onSubmit={(event) => { event.preventDefault(); setApplied(search); }}>
        <Field id="announcement-search" label="Search"><input id="announcement-search" className={control} value={search} onChange={(event) => setSearch(event.target.value)} /></Field>
        <FormActions><Button type="submit">Apply</Button></FormActions>
      </form>
      {list.loading ? <p aria-busy="true">Loading announcements…</p> : null}
      <Notice>{list.error}</Notice>
      {list.data && !list.data.items.length ? <Empty>No announcements for you.</Empty> : null}
      <ul className="grid gap-3">
        {list.data?.items?.map((item) => (
          <li key={item.id} className="rounded-2xl bg-white p-4 shadow-sm">
            <h2 className="font-semibold text-[#0F3A5A]">{item.title}</h2>
            <p className="mt-1 text-sm">{item.body}</p>
            <p className="mt-2 text-xs text-slate-500">{item.audience}{item.team_name ? ` · ${item.team_name}` : ""} · {item.author_name} · {formatWhen(item.created_at)}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
