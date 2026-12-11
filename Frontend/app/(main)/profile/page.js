"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";
import { useSession } from "@/components/Session";
import { profileHref } from "@/lib/profilePath";

export default function ProfilePage() {
  const { user } = useSession();
  const router = useRouter();
  useEffect(() => {
    if (user) router.replace(profileHref(user));
  }, [user, router]);
  return <p>Opening your profile…</p>;
}
