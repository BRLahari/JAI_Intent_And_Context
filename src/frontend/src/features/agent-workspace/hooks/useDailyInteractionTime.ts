import { useEffect, useState } from "react";

type Interval = [number, number];
const DAY_MS = 86_400_000;
const IST_OFFSET_MS = 19_800_000;

export function indiaDayStart(now: number): number {
  return Math.floor((now + IST_OFFSET_MS) / DAY_MS) * DAY_MS - IST_OFFSET_MS;
}

export function mergeInteractionIntervals(intervals: Interval[]): Interval[] {
  const merged: Interval[] = [];
  for (const [start, end] of [...intervals].sort((a, b) => a[0] - b[0])) {
    if (!Number.isFinite(start) || !Number.isFinite(end) || end < start)
      continue;
    const last = merged.at(-1);
    if (last && start <= last[1]) last[1] = Math.max(last[1], end);
    else merged.push([start, end]);
  }
  return merged;
}

export function interactionTimeToday(
  intervals: Interval[],
  now: number,
): number {
  const midnight = indiaDayStart(now);
  return mergeInteractionIntervals(intervals).reduce(
    (sum, [start, end]) =>
      sum + Math.max(0, Math.min(end, now) - Math.max(start, midnight)),
    0,
  );
}

function readIntervals(key: string): Interval[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(key) ?? "[]");
    return Array.isArray(value)
      ? value.filter(
          (item): item is Interval =>
            Array.isArray(item) &&
            item.length === 2 &&
            item.every((n) => typeof n === "number" && Number.isFinite(n)),
        )
      : [];
  } catch {
    return [];
  }
}

// Counts prompt execution only; an idle open tab never creates an interval.
// Shared user-scoped storage and interval merging prevent overlapping tabs
// from counting the same wall-clock time twice.
export function useDailyInteractionTime(identityKey: string, running: boolean) {
  const key = `jai:interaction-time:ist:${identityKey}`;
  const [milliseconds, setMilliseconds] = useState(() =>
    interactionTimeToday(readIntervals(key), Date.now()),
  );
  useEffect(() => {
    let previous = Date.now();
    let memory = readIntervals(key);
    const tick = () => {
      const now = Date.now();
      const midnight = indiaDayStart(now);
      const stored = [...memory, ...readIntervals(key)].filter(
        ([, end]) => end > midnight,
      );
      // Limit an unexpected suspended-tab gap; do not count sleep as activity.
      if (running) stored.push([Math.max(previous, now - 2000, midnight), now]);
      const merged = mergeInteractionIntervals(stored);
      memory = merged;
      try {
        localStorage.setItem(key, JSON.stringify(merged));
      } catch {
        /* Still display in-memory usage if storage is unavailable. */
      }
      setMilliseconds(interactionTimeToday(merged, now));
      previous = now;
    };
    tick();
    const timer = window.setInterval(tick, 1000);
    const sync = (event: StorageEvent) => {
      if (event.key === key)
        setMilliseconds(interactionTimeToday(readIntervals(key), Date.now()));
    };
    window.addEventListener("storage", sync);
    return () => {
      tick();
      window.clearInterval(timer);
      window.removeEventListener("storage", sync);
    };
  }, [key, running]);
  return milliseconds;
}
