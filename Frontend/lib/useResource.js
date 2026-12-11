"use client";

import { useEffect, useState } from "react";
import { api } from "./api";

export function useResource(path, enabled = true) {
  const [state, setState] = useState({ loading: Boolean(path && enabled), error: "", data: null });
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (!path || !enabled) return undefined;
    let active = true;
    queueMicrotask(() => {
      if (active) setState((current) => ({ ...current, loading: true, error: "" }));
    });
    api(path, { fresh: tick > 0 })
      .then((data) => {
        if (active) setState({ loading: false, error: "", data });
      })
      .catch((error) => {
        if (active) setState((current) => ({ loading: false, error: error.message || "Could not load this page.", data: current.data }));
      });
    return () => {
      active = false;
    };
  }, [path, enabled, tick]);

  return {
    ...state,
    reload: () => setTick((value) => value + 1),
    replace: (data) => setState({ loading: false, error: "", data }),
  };
}

export function queryString(values) {
  const params = new URLSearchParams();
  Object.entries(values).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== "") params.set(key, String(value));
  });
  const text = params.toString();
  return text ? `?${text}` : "";
}
