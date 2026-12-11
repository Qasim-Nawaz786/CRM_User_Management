"use client";

import { createContext, useContext, useEffect, useState } from "react";
import { usePathname, useRouter } from "next/navigation";
import { api } from "@/lib/api";

const SessionContext = createContext(null);

export function SessionProvider({ children }) {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);
  const pathname = usePathname();
  const router = useRouter();
  const publicPage = pathname === "/login" || pathname === "/forgot-password" || pathname === "/reset-password" || pathname === "/invite";

  useEffect(() => {
    api("/api/me")
      .then(setUser)
      .catch(() => setUser(null))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (loading) return;
    if (!user && !publicPage) router.replace("/login");
    if (user && pathname === "/login") router.replace("/dashboard");
  }, [loading, user, publicPage, pathname, router]);

  function signIn(employee) {
    setUser(employee);
    router.replace("/dashboard");
    api("/api/me")
      .then(setUser)
      .catch(() => setUser(employee));
  }

  async function signOut() {
    try {
      await api("/api/auth/logout", { method: "POST" });
    } catch {
      setUser(null);
    }
    setUser(null);
    router.replace("/login");
  }

  return (
    <SessionContext.Provider value={{ user, loading, signIn, signOut, setUser }}>
      {children}
    </SessionContext.Provider>
  );
}

export function useSession() {
  return useContext(SessionContext);
}
