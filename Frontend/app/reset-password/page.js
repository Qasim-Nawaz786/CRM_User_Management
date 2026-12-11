"use client";

import { useState } from "react";
import Link from "next/link";
import { Button, Field, Notice, control } from "@/components/ui";
import { api } from "@/lib/api";

export default function ResetPasswordPage() {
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
      const result = await api("/api/auth/reset", { method: "POST", body: { token, password } });
      setMessage(result.message);
      window.history.replaceState(null, "", "/reset-password");
    } catch (err) {
      setError(err.message);
    } finally {
      setPending(false);
    }
  }

  return (
    <main id="content" className="mx-auto grid min-h-screen max-w-md content-center p-6">
      <form className="grid gap-4 rounded-2xl bg-white p-6 shadow-sm" onSubmit={submit}>
        <h1 className="text-2xl font-bold text-[#0F3A5A]">Choose a new password</h1>
        <Notice>{error}</Notice>
        <Notice tone="success">{message}</Notice>
        <Field id="password" label="New password">
          <input id="password" className={control} type="password" autoComplete="new-password" minLength={8} required value={password} onChange={(event) => setPassword(event.target.value)} />
        </Field>
        <Button type="submit" disabled={pending}>{pending ? "Saving…" : "Update password"}</Button>
        <Link className="text-sm font-semibold text-[#0F3A5A]" href="/login">Back to sign in</Link>
      </form>
    </main>
  );
}
