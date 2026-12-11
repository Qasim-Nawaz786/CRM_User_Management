"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import Logo from "./Logo";
import { useSession } from "./Session";

const NAV = [
  { href: "/dashboard", label: "Dashboard", roles: ["CEO", "Manager", "User"] },
  { href: "/departments", label: "Departments", roles: ["CEO"] },
  { href: "/users", label: "People", roles: ["CEO", "Manager"], capability: "people" },
  { href: "/delegation", label: "Delegate", roles: [], capability: "delegate" },
  { href: "/attendance", label: "Attendance", roles: ["CEO", "Manager", "User"] },
  { href: "/leaves", label: "Leave", roles: ["CEO", "Manager", "User"] },
  { href: "/interviews", label: "Interviews", roles: ["CEO", "Manager"], capability: "interviews" },
  { href: "/tasks", label: "Tasks", roles: ["CEO", "Manager", "User"] },
  { href: "/performance", label: "Performance", roles: ["CEO", "Manager", "User"] },
  { href: "/salary", label: "Salary", roles: ["CEO", "Manager", "User"] },
  { href: "/announcements", label: "Announcements", roles: ["CEO", "Manager", "User"] },
  { href: "/settings", label: "Settings", roles: ["CEO"] },
  { href: "/profile", label: "My profile", roles: ["CEO", "Manager", "User"] },
];

export default function Shell({ children }) {
  const { user, loading, signOut } = useSession();
  const pathname = usePathname();
  const [open, setOpen] = useState(false);
  const items = NAV.filter((item) => {
    if (!user) return false;
    if (item.roles.includes(user.role)) return true;
    return Boolean(item.capability && user.capabilities?.[item.capability]);
  });

  useEffect(() => {
    function onKey(event) {
      if (event.key === "Escape") setOpen(false);
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  if (loading || !user) {
    return <p className="p-8 text-sm text-[#0F3A5A]">Loading your workspace…</p>;
  }

  return (
    <div className="min-h-screen md:grid md:grid-cols-[260px_1fr]">
      {open ? (
        <button className="fixed inset-0 z-30 bg-slate-900/40 md:hidden" aria-label="Close menu" onClick={() => setOpen(false)} />
      ) : null}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-[260px] bg-[#0F3A5A] text-white transition-transform md:static md:translate-x-0 ${open ? "translate-x-0" : "-translate-x-full"}`}
      >
        <div className="border-b border-white/10 px-5 py-5">
          <Logo light />
        </div>
        <nav id="main-nav" className="grid gap-1 p-3" aria-label="Main">
          {items.map((item) => {
            const active = pathname === item.href || pathname.startsWith(`${item.href}/`);
            return (
              <Link
                key={item.href}
                href={item.href}
                onClick={() => setOpen(false)}
                className={`rounded-lg px-3 py-2 text-sm font-semibold ${active ? "bg-[#E31E24]" : "hover:bg-white/10"}`}
                aria-current={active ? "page" : undefined}
              >
                {item.label}
              </Link>
            );
          })}
        </nav>
      </aside>
      <div className="min-w-0">
        <header className="sticky top-0 z-20 flex items-center justify-between gap-3 border-b border-slate-200 bg-white px-4 py-3">
          <button className="shrink-0 rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold text-[#0F3A5A] md:hidden" aria-expanded={open} aria-controls="main-nav" onClick={() => setOpen(true)}>
            Menu
          </button>
          <p className="min-w-0 truncate text-sm text-[#0F3A5A]">
            <span className="font-semibold">{user.name}</span>
            <span className="text-slate-500"> · {user.role}{user.department_name || user.team_name ? ` · ${user.department_name || user.team_name}` : ""}</span>
          </p>
          <button className="shrink-0 rounded-lg border border-slate-300 px-3 py-2 text-sm font-semibold text-[#0F3A5A]" onClick={signOut}>
            Log out
          </button>
        </header>
        <main id="content" className="grid min-w-0 gap-5 p-4 md:p-6 [&>*]:min-w-0">
          {children}
        </main>
      </div>
    </div>
  );
}
