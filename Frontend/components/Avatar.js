"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";

function initials(name) {
  return String(name || "")
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0].toUpperCase())
    .join("") || "?";
}

export default function Avatar({ personId, name, version = 0, size = 72 }) {
  const [photo, setPhoto] = useState(null);
  const src = photo?.personId === personId ? photo.src : "";

  useEffect(() => {
    let active = true;
    api(`/api/employees/${personId}/photo`)
      .then((issued) => {
        if (!active) return;
        if (!issued?.url) {
          setPhoto({ personId, src: "" });
          return;
        }
        const target = String(issued.url);
        setPhoto({ personId, src: target });
      })
      .catch(() => {
        if (active) setPhoto({ personId, src: "" });
      });
    return () => {
      active = false;
    };
  }, [personId, version]);

  return (
    <span
      className="inline-flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-[#0F3A5A] font-semibold text-white"
      style={{ width: size, height: size, fontSize: size < 64 ? 14 : 20 }}
    >
      {src ? (
        // Signed URLs expire and are not a Next.js image host.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          src={src}
          alt=""
          className="h-full w-full object-cover"
          onError={() => setPhoto({ personId, src: "" })}
        />
      ) : (
        <span aria-hidden="true">{initials(name)}</span>
      )}
      <span className="sr-only">{src ? `${name} profile photo` : `${name} initials`}</span>
    </span>
  );
}
