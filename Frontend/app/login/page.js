"use client";

import { useState } from "react";
import Link from "next/link";
import Logo from "@/components/Logo";
import { Button, Field, Notice, control } from "@/components/ui";
import { useSession } from "@/components/Session";
import { api } from "@/lib/api";

export default function LoginPage() {
  const { signIn } = useSession();
  const [form, setForm] = useState({ email: "", password: "" });
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      const employee = await api("/api/auth/login", { method: "POST", body: form });
      signIn(employee);
    } catch (err) {
      setError(err.message || "Email or password is incorrect.");
    } finally {
      setPending(false);
    }
  }

  return (
    <main id="content" className="grid min-h-screen lg:grid-cols-2">
      <section className="hidden bg-[#0F3A5A] p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <Logo light />
        <div>
          <h1 className="max-w-md text-4xl font-bold">The internal workspace for Westcrew Networks.</h1>
          <p className="mt-4 max-w-md text-white/80">Attendance, leave, interviews, tasks, and salary in one place.</p>
        </div>
        <p className="text-sm text-white/70">Times are shown in Asia/Karachi.</p>
      </section>
      <section className="flex items-center justify-center p-6">
        <form className="grid w-full max-w-md gap-4 rounded-2xl bg-white p-6 shadow-sm" onSubmit={submit}>
          <div className="lg:hidden">
            <Logo />
          </div>
          <h2 className="text-2xl font-bold text-[#0F3A5A]">Sign in</h2>
          <Notice>{error}</Notice>
          <Field id="email" label="Email">
            <input id="email" className={control} type="email" autoComplete="username" required value={form.email} onChange={(event) => setForm({ ...form, email: event.target.value })} />
          </Field>
          <Field id="password" label="Password">
            <input id="password" className={control} type="password" autoComplete="current-password" required value={form.password} onChange={(event) => setForm({ ...form, password: event.target.value })} />
          </Field>
          <Button type="submit" disabled={pending}>{pending ? "Signing in…" : "Sign in"}</Button>
          <Link className="text-sm font-semibold text-[#E31E24]" href="/forgot-password">
            Forgot password
          </Link>
        </form>
      </section>
    </main>
  );
}
