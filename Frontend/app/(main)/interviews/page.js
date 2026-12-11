"use client";

import Link from "next/link";
import { Suspense, useState } from "react";
import { useSearchParams } from "next/navigation";
import Pager from "@/components/Pager";
import { useSession } from "@/components/Session";
import { Button, Empty, Field, FormActions, Notice, control } from "@/components/ui";
import { formatWhen } from "@/lib/format";
import { queryString, useResource } from "@/lib/useResource";

function InterviewsContent() {
  const { user } = useSession();
  const params = useSearchParams();
  const [filters, setFilters] = useState({ search: "", status: params.get("status") || "", page: 1 });
  const [applied, setApplied] = useState(filters);
  const list = useResource(user ? `/api/candidates${queryString({ ...applied, page_size: 20 })}` : "", Boolean(user));

  return (
    <div className="grid gap-4">
      <div className="flex items-center justify-between gap-3">
        <h1 className="text-2xl font-bold text-[#0F3A5A]">Interviews</h1>
        <Link className="rounded-lg bg-[#E31E24] px-4 py-2 text-sm font-semibold text-white" href="/interviews/new">Add candidate</Link>
      </div>
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 shadow-sm sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); setApplied({ ...filters, page: 1 }); }}>
        <Field id="search" label="Search"><input id="search" className={control} value={filters.search} onChange={(event) => setFilters({ ...filters, search: event.target.value })} /></Field>
        <Field id="status" label="Interview status">
          <select id="status" className={control} value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value })}>
            <option value="">All</option><option>Scheduled</option><option>Selected</option><option>Rejected</option><option>On Hold</option>
          </select>
        </Field>
        <FormActions><Button type="submit">Apply</Button></FormActions>
      </form>
      {list.loading ? <p aria-busy="true">Loading candidates…</p> : null}
      <Notice>{list.error}</Notice>
      {list.data && !list.data.items.length ? <Empty>No candidates match these filters.</Empty> : null}
      {list.data?.items?.length ? (
        <div className="min-w-0 overflow-x-auto rounded-2xl bg-white">
          <table className="w-full min-w-[760px] text-left text-sm">
            <caption className="sr-only">Candidates</caption>
            <thead className="bg-slate-50"><tr>{["Name", "Position", "Team", "Interview", "Status", "Joining"].map((heading) => <th key={heading} className="px-3 py-2" scope="col">{heading}</th>)}</tr></thead>
            <tbody>
              {list.data.items.map((item) => (
                <tr key={item.id} className="border-t border-slate-100">
                  <td className="px-3 py-2"><Link className="font-semibold text-[#E31E24]" href={`/interviews/${item.id}`}>{item.name}</Link></td>
                  <td className="px-3 py-2">{item.position}</td>
                  <td className="px-3 py-2">{item.team_name}</td>
                  <td className="px-3 py-2">{formatWhen(item.interview_at)}</td>
                  <td className="px-3 py-2">{item.status}</td>
                  <td className="px-3 py-2">{item.joining}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {list.data ? <Pager page={list.data.page} pageSize={list.data.page_size} total={list.data.total} onPage={(page) => { const next = { ...applied, page }; setApplied(next); setFilters(next); }} /> : null}
    </div>
  );
}

export default function InterviewsPage() {
  return <Suspense fallback={<p>Loading interviews…</p>}><InterviewsContent /></Suspense>;
}
