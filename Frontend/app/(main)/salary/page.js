"use client";

import { useState } from "react";
import { useSession } from "@/components/Session";
import { Button, Empty, Field, FormActions, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMoney, monthValue } from "@/lib/format";
import { queryString, useResource } from "@/lib/useResource";

const EMPTY = { employee_id: "", month: monthValue(), base_salary: "", bonus: "0", advance: "0", deduction: "0" };

export default function SalaryPage() {
  const { user } = useSession();
  const [month, setMonth] = useState("");
  const [search, setSearch] = useState("");
  const [applied, setApplied] = useState({ month: "", search: "" });
  const [form, setForm] = useState(EMPTY);
  const [edit, setEdit] = useState(null);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [fields, setFields] = useState({});
  const people = useResource(user?.role === "CEO" ? "/api/employees?page_size=100" : "", user?.role === "CEO");
  const list = useResource(user ? `/api/salary${queryString({ ...applied, page_size: 50 })}` : "", Boolean(user));

  async function create(event) {
    event.preventDefault();
    setError("");
    setMessage("");
    try {
      await api("/api/salary", { method: "POST", body: form });
      setMessage("Salary record saved.");
      setForm(EMPTY);
      list.reload();
    } catch (err) {
      setError(err.message);
      setFields(err.fields || {});
    }
  }

  async function update(event) {
    event.preventDefault();
    setError("");
    try {
      await api(`/api/salary/${edit.id}`, {
        method: "PUT",
        body: { ...edit, version: edit.version },
      });
      setMessage("Salary record updated.");
      setEdit(null);
      list.reload();
    } catch (err) {
      setError(err.message);
      if (err.data?.record) setEdit(err.data.record);
      list.reload();
    }
  }

  return (
    <div className="grid gap-4">
      <h1 className="text-2xl font-bold text-[#0F3A5A]">Salary</h1>
      <p className="text-sm text-slate-600">Amounts are in PKR. Net salary is base + bonus − advance − deduction.</p>
      <Notice>{error}</Notice>
      <Notice tone="success">{message}</Notice>
      {user?.role === "CEO" ? (
        <form className="grid gap-3 rounded-2xl bg-white p-4 md:grid-cols-3" onSubmit={create}>
          <Field id="employee_id" label="Employee" error={fields.employee_id}>
            <select id="employee_id" className={control} required value={form.employee_id} onChange={(event) => setForm({ ...form, employee_id: event.target.value })}>
              <option value="">Choose a person</option>
              {people.data?.items?.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}
            </select>
          </Field>
          <Field id="pay-month" label="Month"><input id="pay-month" type="month" className={control} required value={form.month} onChange={(event) => setForm({ ...form, month: event.target.value })} /></Field>
          {["base_salary", "bonus", "advance", "deduction"].map((key) => (
            <Field key={key} id={key} label={key.replace("_", " ")} error={fields[key]}>
              <input id={key} className={control} inputMode="decimal" required value={form[key]} onChange={(event) => setForm({ ...form, [key]: event.target.value })} />
            </Field>
          ))}
          <FormActions><Button type="submit">Save salary</Button></FormActions>
        </form>
      ) : null}
      <form className="grid min-w-0 gap-3 rounded-2xl bg-white p-4 shadow-sm sm:grid-cols-2" onSubmit={(event) => { event.preventDefault(); setApplied({ month, search }); }}>
        <Field id="filter-month" label="Month"><input id="filter-month" type="month" className={control} value={month} onChange={(event) => setMonth(event.target.value)} /></Field>
        {user?.role === "CEO" ? <Field id="salary-search" label="Search name"><input id="salary-search" className={control} value={search} onChange={(event) => setSearch(event.target.value)} /></Field> : null}
        <FormActions><Button type="submit">Apply</Button></FormActions>
      </form>
      {list.loading ? <p aria-busy="true">Loading salary…</p> : null}
      <Notice>{list.error}</Notice>
      {list.data && !list.data.items.length ? <Empty>No salary records match these filters.</Empty> : null}
      {list.data?.items?.length ? (
        <div className="min-w-0 overflow-x-auto rounded-2xl bg-white">
          <table className="w-full min-w-[760px] text-left text-sm">
            <caption className="sr-only">Salary records</caption>
            <thead className="bg-slate-50"><tr>{["Employee", "Month", "Base", "Bonus", "Advance", "Deduction", "Net"].map((heading) => <th key={heading} className="px-3 py-2" scope="col">{heading}</th>)}</tr></thead>
            <tbody>
              {list.data.items.map((row) => (
                <tr key={row.id} className="border-t border-slate-100">
                  <td className="px-3 py-2">{row.employee_name}</td>
                  <td className="px-3 py-2">{String(row.payroll_month).slice(0, 7)}</td>
                  <td className="px-3 py-2">{formatMoney(row.base_salary)}</td>
                  <td className="px-3 py-2">{formatMoney(row.bonus)}</td>
                  <td className="px-3 py-2">{formatMoney(row.advance)}</td>
                  <td className="px-3 py-2">{formatMoney(row.deduction)}</td>
                  <td className="px-3 py-2 font-semibold">{formatMoney(row.net_salary)}{user?.role === "CEO" ? <button className="ml-2 text-[#E31E24]" type="button" onClick={() => setEdit(row)}>Edit</button> : null}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {edit ? (
        <form className="grid gap-3 rounded-2xl bg-white p-4 md:grid-cols-2" onSubmit={update}>
          <h2 className="md:col-span-2 font-semibold text-[#0F3A5A]">Edit {edit.employee_name}</h2>
          {["base_salary", "bonus", "advance", "deduction"].map((key) => (
            <Field key={key} id={`edit-${key}`} label={key.replace("_", " ")}>
              <input id={`edit-${key}`} className={control} value={edit[key]} onChange={(event) => setEdit({ ...edit, [key]: event.target.value })} />
            </Field>
          ))}
          <FormActions><Button type="submit">Update record</Button></FormActions>
        </form>
      ) : null}
    </div>
  );
}
