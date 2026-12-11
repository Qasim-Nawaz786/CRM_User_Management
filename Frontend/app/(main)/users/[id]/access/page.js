"use client";

import { useParams, useRouter } from "next/navigation";
import { useEffect, useState } from "react";
import { useSession } from "@/components/Session";
import { Button, Field, FormActions, Notice, Switch, control } from "@/components/ui";
import { api } from "@/lib/api";
import { employeeLookupPath, isEmployeeId, profileHref } from "@/lib/profilePath";
import { useResource } from "@/lib/useResource";

const MODULES = ["People", "Attendance", "Leave", "Tasks", "Interviews", "Performance", "Announcements"];

function roleAllows(row, role) {
  if (role === "CEO") return true;
  if (role === "Manager") return row.manager_default;
  return false;
}

export default function AccessPage() {
  const params = useParams();
  const router = useRouter();
  const key = String(params.id || "");
  const { user } = useSession();
  const directId = isEmployeeId(key) ? key : "";
  const lookup = useResource(user?.role === "CEO" && !directId ? employeeLookupPath(key) : "", Boolean(user?.role === "CEO" && !directId));
  const employeeId = directId || lookup.data?.id || "";
  const access = useResource(user?.role === "CEO" && employeeId ? `/api/employees/${employeeId}/access` : "", Boolean(user?.role === "CEO" && employeeId));
  const teams = useResource(user?.role === "CEO" ? "/api/teams" : "", user?.role === "CEO");
  const [moduleName, setModuleName] = useState("People");
  const [roleOverride, setRoleOverride] = useState(null);
  const [teamOverride, setTeamOverride] = useState(null);
  const [drafts, setDrafts] = useState({});
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [pending, setPending] = useState(false);
  const employee = access.data?.employee;

  useEffect(() => {
    if (employee?.slug && directId) router.replace(profileHref(employee, "/access"));
  }, [employee, directId, router]);
  const role = roleOverride || employee?.role || "User";
  const teamId = teamOverride === null ? employee?.team_id || "" : teamOverride;
  const lastCeo = employee?.role === "CEO" && employee?.status === "Active" && access.data?.active_ceos <= 1;

  function effectFor(row) {
    return drafts[row.action]?.effect || row.effect;
  }

  function delegateFor(row) {
    if (drafts[row.action]) return drafts[row.action].can_delegate;
    return row.can_delegate;
  }

  function allowedFor(row, nextRole = role) {
    const effect = effectFor(row);
    if (effect === "deny") return false;
    if (effect === "allow") return true;
    return roleAllows(row, nextRole);
  }

  function setSwitch(row, on) {
    const canDelegate = on ? delegateFor(row) : false;
    const effect = on === roleAllows(row, role) ? "inherit" : on ? "allow" : "deny";
    setDrafts({ ...drafts, [row.action]: { effect, can_delegate: effect === "allow" ? canDelegate : false } });
  }

  function setDelegate(row, on) {
    const effect = effectFor(row) === "inherit" && on ? "allow" : effectFor(row);
    setDrafts({
      ...drafts,
      [row.action]: { effect: effect === "deny" ? "allow" : effect, can_delegate: on },
    });
  }

  const rows = (access.data?.items || []).filter((row) => row.module === moduleName);
  const gained = [];
  const lost = [];
  if (employee && role !== employee.role) {
    for (const row of access.data?.items || []) {
      const before = roleAllows(row, employee.role) || row.effect === "allow";
      const after = allowedFor(row, role);
      if (row.effect === "deny" && role !== "CEO") continue;
      if (!before && after) gained.push(row.label);
      if (before && !after && row.effect !== "allow") lost.push(row.label);
    }
  }

  async function save(event) {
    event.preventDefault();
    setPending(true);
    setError("");
    setMessage("");
    try {
      const saved = await api(`/api/employees/${employee.id}/access/batch`, {
        method: "PUT",
        body: {
          role,
          team_id: role === "CEO" ? null : teamId || null,
          clear_department: role === "User" && !teamId,
          grants: Object.entries(drafts).map(([action, draft]) => ({
            action,
            effect: draft.effect,
            can_delegate: role === "Manager" && draft.can_delegate,
          })),
        },
      });
      access.replace({ ...access.data, employee: saved.employee, items: saved.items });
      setDrafts({});
      setRoleOverride(null);
      setTeamOverride(null);
      setMessage("Access saved.");
    } catch (err) {
      setError(err.message);
    } finally {
      setPending(false);
    }
  }

  if (user && user.role !== "CEO") return <Notice>Only the CEO can manage access.</Notice>;
  if (lookup.error) return <Notice>{lookup.error}</Notice>;
  if (access.error && !employee) return <Notice>{access.error}</Notice>;
  if (!employee) return <p aria-busy="true">Loading access…</p>;

  return (
    <form className="grid gap-4" onSubmit={save}>
      <div>
        <h1 className="text-2xl font-bold text-[#0F3A5A]">Manage access</h1>
        <p className="text-sm text-slate-600">{employee.name} · {employee.email}</p>
      </div>
      <Notice>{error || access.error}</Notice>
      <Notice tone="success">{message}</Notice>
      <div className="grid gap-3 rounded-2xl bg-white p-4 shadow-sm md:grid-cols-2">
        <Field id="access-role" label="Role">
          <select
            id="access-role"
            className={control}
            value={role}
            onChange={(event) => {
              setRoleOverride(event.target.value);
              if (event.target.value === "CEO") setTeamOverride("");
            }}
          >
            <option disabled={lastCeo}>User</option>
            <option disabled={lastCeo}>Manager</option>
            <option>CEO</option>
          </select>
        </Field>
        {role === "CEO" ? (
          <p className="self-end text-sm text-slate-600">The CEO is not assigned to a department and can use every action.</p>
        ) : (
          <Field id="access-department" label="Department">
            <select id="access-department" className={control} value={teamId} onChange={(event) => setTeamOverride(event.target.value)}>
              {role === "User" ? <option value="">No department</option> : null}
              {teams.data?.items?.map((team) => (
                <option key={team.id} value={team.id}>{team.name}</option>
              ))}
            </select>
          </Field>
        )}
      </div>
      {lastCeo ? <Notice tone="info">This is the only active CEO. Choose another CEO before changing this role.</Notice> : null}
      {role !== employee.role ? (
        <div className="rounded-2xl bg-white p-4 text-sm shadow-sm">
          <p className="font-semibold text-[#0F3A5A]">Before you save, {employee.name} would {role === "CEO" ? "gain every action" : "see different access"}.</p>
          {gained.length ? <p className="mt-2">Gains: {gained.join(", ")}.</p> : null}
          {lost.length ? <p className="mt-1">Loses: {lost.join(", ")}.</p> : null}
          {!gained.length && !lost.length ? <p className="mt-2">No role-default actions change. Saved CEO decisions stay in place.</p> : null}
        </div>
      ) : null}
      <Field id="access-module" label="Module">
        <select id="access-module" className={control} value={moduleName} onChange={(event) => setModuleName(event.target.value)}>
          {MODULES.map((name) => <option key={name}>{name}</option>)}
        </select>
      </Field>
      <div className="grid gap-3">
        {rows.map((row) => {
          const on = allowedFor(row);
          const source = drafts[row.action] ? "Unsaved change" : row.effect === "inherit" ? "Role default" : "CEO override";
          return (
            <article key={row.action} className="grid gap-3 rounded-2xl bg-white p-4 shadow-sm md:grid-cols-[1fr_auto] md:items-center">
              <div>
                <h2 className="font-semibold text-[#0F3A5A]">{row.label}</h2>
                <p className="text-sm text-slate-600">{row.scope} · {source}</p>
              </div>
              <div className="flex flex-wrap items-center gap-3">
                <Switch checked={on} label={row.label} onChange={(value) => setSwitch(row, value)} />
                {row.delegable && role === "Manager" ? (
                  <label className="flex items-center gap-2 text-sm font-semibold text-[#0F3A5A]">
                    Can delegate
                    <Switch checked={on && delegateFor(row)} label={`${row.label} can delegate`} onChange={(value) => setDelegate(row, value)} />
                  </label>
                ) : null}
                <Button type="button" tone="quiet" onClick={() => setDrafts({ ...drafts, [row.action]: { effect: "inherit", can_delegate: false } })}>
                  Reset to role default
                </Button>
              </div>
            </article>
          );
        })}
      </div>
      <FormActions>
        <Button type="submit" disabled={pending || (lastCeo && role !== "CEO")}>{pending ? "Saving…" : "Save changes"}</Button>
      </FormActions>
    </form>
  );
}
