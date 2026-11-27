import { useCallback, useEffect, useRef, useState } from 'react';
import type { ScreensNow } from './types';

export function usePolling<T>(read: () => Promise<T>, intervalMs: number | null) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const reader = useRef(read);
  reader.current = read;
  const reload = useRef<() => void>();
  const refresh = useCallback(() => reload.current?.(), []);

  useEffect(() => {
    if (intervalMs === null) return;
    const delay = intervalMs;
    let alive = true, reading = false, dirty = false;
    let timer: number;
    async function load() {
      if (reading) { dirty = true; return; }
      clearTimeout(timer);
      if (document.hidden) { timer = window.setTimeout(load, delay); return; }
      reading = true;
      try {
        const result = await reader.current();
        if (alive) { setData(result); setError(null); }
      } catch (e) {
        if (alive) setError(e instanceof Error ? e : new Error(String(e)));
      } finally {
        reading = false;
        if (alive) timer = window.setTimeout(load, dirty ? 0 : delay);
        dirty = false;
      }
    }
    reload.current = load;
    void load();
    return () => { alive = false; clearTimeout(timer); reload.current = undefined; };
  }, [intervalMs]);
  return { data, error, refresh };
}

export function useScreens(read: () => Promise<ScreensNow>, intervalMs: number | null = 2500) {
  const { data, error, refresh } = usePolling(read, intervalMs);
  return { screens: data?.screens ?? null, unread: error !== null, error, refresh };
}
