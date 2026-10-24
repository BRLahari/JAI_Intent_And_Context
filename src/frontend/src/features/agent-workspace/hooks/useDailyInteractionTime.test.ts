import { act, renderHook } from "@testing-library/react";
import {
  indiaDayStart,
  interactionTimeToday,
  useDailyInteractionTime,
} from "./useDailyInteractionTime";

beforeEach(() => {
  jest.useFakeTimers();
  jest.setSystemTime(new Date("2026-10-22T10:00:00+05:30"));
  localStorage.clear();
});
afterEach(() => jest.useRealTimers());

it("counts sending-to-response time and excludes idle tab time", () => {
  const { result, rerender } = renderHook(
    ({ running }) => useDailyInteractionTime("admin-test", running),
    { initialProps: { running: false } },
  );
  act(() => jest.advanceTimersByTime(60000));
  expect(result.current).toBe(0);
  rerender({ running: true });
  act(() => jest.advanceTimersByTime(10000));
  expect(result.current).toBe(10000);
  rerender({ running: false });
  act(() => jest.advanceTimersByTime(60000));
  expect(result.current).toBe(10000);
});

it("resets at midnight IST while an idle tab stays open", () => {
  jest.setSystemTime(new Date("2026-10-22T23:59:50+05:30"));
  const { result, rerender } = renderHook(
    ({ running }) => useDailyInteractionTime("midnight-test", running),
    { initialProps: { running: true } },
  );
  act(() => jest.advanceTimersByTime(5000));
  expect(result.current).toBe(5000);
  rerender({ running: false });
  act(() => jest.advanceTimersByTime(6000));
  expect(result.current).toBe(0);
});

it("counts only post-midnight time for an interaction crossing midnight", () => {
  const now = Date.parse("2026-10-23T00:00:03+05:30");
  const midnight = indiaDayStart(now);
  expect(interactionTimeToday([[midnight - 5000, midnight + 3000]], now)).toBe(
    3000,
  );
});

it("does not double-count overlapping activity from multiple tabs", () => {
  const now = Date.now();
  expect(
    interactionTimeToday(
      [
        [now - 10000, now],
        [now - 5000, now],
      ],
      now,
    ),
  ).toBe(10000);
});

it("restores today's measured time after remounting", () => {
  const first = renderHook(() => useDailyInteractionTime("persist-test", true));
  act(() => jest.advanceTimersByTime(5000));
  first.unmount();
  const second = renderHook(() =>
    useDailyInteractionTime("persist-test", false),
  );
  expect(second.result.current).toBe(5000);
});
