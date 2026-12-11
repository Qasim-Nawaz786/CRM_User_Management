"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import Pager from "@/components/Pager";
import { useSession } from "@/components/Session";
import { Button, Empty, Field, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { profileHref } from "@/lib/profilePath";
import { formatDate } from "@/lib/format";
import { queryString, useResource } from "@/lib/useResource";

function UsersContent() {
  const { user } = useSession();
  const params = useSearchParams();
  const [filters, setFilters] = useState({
    search: "",
    role: "",
    status: params.get("status") || "",
    page: 1,
  });
  const [applied, setApplied] = useState(filters);
  const [assignEmail, setAssignEmail] = useState("");
  const [assignError, setAssignError] = useState("");
  const path = `/api/employees${queryString({ ...applied, page_size: 20 })}`;
  const { data, error, loading } = useResource(path, Boolean(user));

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-[#0F3A5A]">People</h1>
        {user?.role === "CEO" || user?.capabilities?.invite ? <Link className="rounded-lg bg-[#E31E24] px-4 py-2 text-sm font-semibold text-white" href="/users/new">{user?.role === "CEO" ? "Add employee" : "Invite into my department"}</Link> : null}
        {user?.capabilities?.assign ? (
          <form className="grid w-full min-w-0 gap-2 sm:w-auto sm:grid-cols-[minmax(0,16rem)_auto] sm:items-end" onSubmit={async (event) => {
            event.preventDefault();
            setAssignError("");
            try {
              await api("/api/employees/assign-email", { method: "POST", body: { email: assignEmail } });
              setAssignEmail("");
              setApplied({ ...applied });
            } catch (err) {
              setAssignError(err.message);
            }
          }}>
            <label className="text-sm font-semibold text-[#0F3A5A]" htmlFor="assign-email">Add by email
              <input id="assign-email" type="email" required className={`${control} mt-1`} value={assignEmail} onChange={(event) => setAssignEmail(event.target.value)} />
            </label>
            <button className="rounded-lg bg-[#0F3A5A] px-4 py-2 text-sm font-semibold text-white" type="submit">Add to my department</button>
          </form>
        ) : null}
      </div>
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 shadow-sm sm:grid-cols-2 xl:grid-cols-3" onSubmit={(event) => { event.preventDefault(); setApplied({ ...filters, page: 1 }); }}>
        <Field id="search" label="Search">
          <input id="search" className={control} value={filters.search} onChange={(event) => setFilters({ ...filters, search: event.target.value })} />
        </Field>
        <Field id="role" label="Role">
          <select id="role" className={control} value={filters.role} onChange={(event) => setFilters({ ...filters, role: event.target.value })}>
            <option value="">All</option>
            <option>CEO</option>
            <option>Manager</option>
            <option>User</option>
          </select>
        </Field>
        <Field id="status" label="Status">
          <select id="status" className={control} value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value })}>
            <option value="">All</option>
            <option>Active</option>
            <option>Inactive</option>
          </select>
        </Field>
        <FormActions>
          <Button type="button" tone="quiet" onClick={() => { const reset = { search: "", role: "", status: "", page: 1 }; setFilters(reset); setApplied(reset); }}>Reset</Button>
          <Button type="submit">Apply</Button>
        </FormActions>
      </form>
      {loading ? <p aria-busy="true">Loading people…</p> : null}
      <Notice>{error || assignError}</Notice>
      {data && !data.items.length ? <Empty>No people match these filters.</Empty> : null}
      {data?.items?.length ? (
        <div className="min-w-0 overflow-x-auto rounded-2xl bg-white shadow-sm">
          <table className="w-full min-w-[720px] text-left text-sm">
            <caption className="sr-only">Employees</caption>
            <thead className="bg-slate-50 text-[#0F3A5A]">
              <tr>
                {["Name", "Email", "Role", "Department", "Shift", "Joined", "Status"].map((heading) => <th key={heading} scope="col" className="px-3 py-2">{heading}</th>)}
              </tr>
            </thead>
            <tbody>
              {data.items.map((person) => (
                <tr key={person.id} className="border-t border-slate-100">
                  <td className="px-3 py-2"><Link className="font-semibold text-[#E31E24]" href={profileHref(person)}>{person.name}</Link></td>
                  <td className="px-3 py-2">{person.email}</td>
                  <td className="px-3 py-2">{person.role}</td>
                  <td className="px-3 py-2">{person.team_name || "—"}</td>
                  <td className="px-3 py-2">{person.shift}</td>
                  <td className="px-3 py-2">{formatDate(person.joining_date)}</td>
                  <td className="px-3 py-2">{person.status}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {data ? <Pager page={data.page} pageSize={data.page_size} total={data.total} onPage={(page) => { const next = { ...applied, page }; setFilters(next); setApplied(next); }} /> : null}
    </div>
  );
}

export default function UsersPage() {
  return <Suspense fallback={<p>Loading people…</p>}><UsersContent /></Suspense>;
}
