"use client";

import Link from "next/link";
import { useState } from "react";
import { useSession } from "@/components/Session";
import { Button, Empty, Field, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { useResource } from "@/lib/useResource";

export default function DepartmentsPage() {
  const { user } = useSession();
  const list = useResource(user?.role === "CEO" ? "/api/teams" : "", user?.role === "CEO");
  const [name, setName] = useState("");
  const [error, setError] = useState("");

  async function create(event) {
    event.preventDefault();
    setError("");
    try {
      await api("/api/teams", { method: "POST", body: { name } });
      setName("");
      list.reload();
    } catch (err) {
      setError(err.message);
    }
  }

  if (user && user.role !== "CEO") return <Notice>Only the CEO can manage departments.</Notice>;

  return (
    <div className="grid gap-4">
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Departments</h1>
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 shadow-sm" onSubmit={create}>
        <Field id="department-name" label="Create department">
          <input id="department-name" className={control} required value={name} onChange={(event) => setName(event.target.value)} />
        </Field>
        <FormActions><Button type="submit">Create department</Button></FormActions>
      </form>
      <Notice>{error || list.error}</Notice>
      {list.data && !list.data.items.length ? <Empty>No departments yet.</Empty> : null}
      <ul className="grid gap-3">
        {list.data?.items?.map((department) => (
          <li key={department.id} className="rounded-2xl bg-white p-4 shadow-sm">
            <Link className="text-lg font-semibold text-[#E31E24]" href={`/departments/${department.id}`}>
              {department.name}
            </Link>
            <p className="mt-1 text-sm text-slate-600">
              {department.member_count} active members · Manager {department.manager_name || "not assigned"}
            </p>
          </li>
        ))}
      </ul>
    </div>
  );
}
