"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message); }
}

const OFFLINE = "NAVI is not responding. Check that the program is still running.";

export async function api<T>(path: string, options: { method?: string; body?: unknown; form?: FormData } = {}): Promise<T> {
  let r: Response;
  try {
    r = await fetch(`/api/v1/${path}`, {
      method: options.method ?? (options.body !== undefined || options.form ? "POST" : "GET"),
      headers: options.body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: options.form ?? (options.body !== undefined ? JSON.stringify(options.body) : undefined),
    });
  } catch {
    throw new ApiError(0, "network", OFFLINE);
  }
  if (r.status === 204) return undefined as T;
  const text = await r.text();
  let data: unknown;
  try { data = JSON.parse(text); } catch { data = null; }
  if (!r.ok) {
    const e = (data as { error?: { code: string; message: string } } | null)?.error;
    throw new ApiError(r.status, e?.code ?? "error", e?.message ?? OFFLINE);
  }
  return data as T;
}

/* When the chat changes something, the open pages update by themselves. */
const listeners = new Set<() => void>();
export const notify = () => listeners.forEach((f) => f());

export function useData<T>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [loading, setLoading] = useState(false);
  const turn = useRef(0);
  const reload = useCallback(async () => {
    if (!path) return;
    const mine = ++turn.current;
    setLoading(true);
    try {
      const d = await api<T>(path);
      if (mine === turn.current) { setData(d); setError(null); }
    } catch (e) {
      if (mine === turn.current) setError(e as ApiError);
    } finally {
      if (mine === turn.current) setLoading(false);
    }
  }, [path]);
  useEffect(() => {
    reload();
    listeners.add(reload);
    return () => { listeners.delete(reload); };
  }, [reload]);
  return { data, error, loading, reload, setData };
}
