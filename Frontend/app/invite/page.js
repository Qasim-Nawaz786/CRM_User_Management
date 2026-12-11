"use client";

import { useState } from "react";
import Link from "next/link";
import { Button, Field, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";

export default function InvitePage() {
  const [password, setPassword] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setPending(true);
    setError("");
    try {
      const token = window.location.hash.replace(/^#/, "");
      if (!token) throw new Error("This link is invalid or has expired.");
      const result = await api("/api/auth/invite", { method: "POST", body: { token, password } });
      setMessage(result.message);
      window.history.replaceState(null, "", "/invite");
    } catch (err) {
      setError(err.message);
    } finally {
      setPending(false);
    }
  }

  return (
    <main id="content" className="mx-auto grid min-h-screen max-w-md content-center p-6">
      <form className="grid gap-4 rounded-2xl bg-white p-6 shadow-sm" onSubmit={submit}>
        <h1 className="text-2xl font-bold text-[#0F3A5A]">Choose your password</h1>
        <p className="text-sm text-slate-600">Your role and department are already set. This link cannot change them.</p>
        <Notice>{error}</Notice>
        <Notice tone="success">{message}</Notice>
        <Field id="password" label="Password">
          <input id="password" className={control} type="password" autoComplete="new-password" minLength={8} required value={password} onChange={(event) => setPassword(event.target.value)} />
        </Field>
        <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Save password"}</Button>
        <Link className="text-sm font-semibold text-[#0F3A5A]" href="/login">Back to sign in</Link>
      </form>
    </main>
  );
}
