import { useEffect, useRef, useState } from "react";

export interface FetchState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function useFetch<T>(load: () => Promise<T>, pollMs?: number, key?: string): FetchState<T> & { reload: () => void } {
  const [state, setState] = useState<FetchState<T>>({ data: null, error: null, loading: true });
  const loadRef = useRef(load);
  loadRef.current = load;
  const reloadRef = useRef<() => void>(() => undefined);
  useEffect(() => {
    let alive = true;
    let lastJson = "";
    setState((prev) => (prev.loading ? prev : { ...prev, loading: true }));
    const run = async () => {
      try {
        const data = await loadRef.current();
        const json = JSON.stringify(data);
        if (!alive || json === lastJson) return;
        lastJson = json;
        setState({ data, error: null, loading: false });
      } catch (error) {
        if (alive) setState((prev) => ({ ...prev, error: errorText(error), loading: false }));
      }
    };
    reloadRef.current = () => void run();
    void run();
    const timer = pollMs === undefined ? undefined : setInterval(() => void run(), pollMs);
    return () => {
      alive = false;
      if (timer !== undefined) clearInterval(timer);
    };
  }, [pollMs, key]);
  return { ...state, reload: () => reloadRef.current() };
}