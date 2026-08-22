/**
 * The login page must not wait for starter projects it will never show.
 *
 * `/login` renders under `AppInitPage`, and `basic_examples` -- every starter project in
 * full, ~866 kB on an instance with 253 flows -- was fetched unconditionally and blocked
 * rendering. Measured on the deployed instance: four of those requests queued behind one
 * Langflow worker at 1.02s, 2.29s, 11.40s and 21.14s, for a 35-second login page. None of
 * it was visible server-side, because the endpoint answers in 271 ms when asked once.
 *
 * Gating the query is only half the fix. A disabled react-query never fetches, so
 * `isFetched` stays false permanently -- and the old readiness rule required it, which
 * would have left the loading overlay up forever and rendered nothing at all. That failure
 * is worse than the slowness it replaces, so it is the first thing covered here.
 */

import { isAppInitReady } from "../app-init-readiness";

const ready = {
  isAutoLoginComplete: true,
  isSessionReady: true,
  isAuthReady: true,
  isExamplesFetched: true,
};

describe("AppInitPage readiness", () => {
  describe("unauthenticated (the login page)", () => {
    it("renders without waiting for starter projects", () => {
      // The regression this exists to prevent: examples are never fetched when logged
      // out, so requiring them means the page never renders.
      expect(
        isAppInitReady({
          ...ready,
          isAuthReady: false,
          isExamplesFetched: false,
        }),
      ).toBe(true);
    });

    it("still waits for the auth check to finish", () => {
      expect(
        isAppInitReady({
          ...ready,
          isAutoLoginComplete: false,
          isAuthReady: false,
          isExamplesFetched: false,
        }),
      ).toBe(false);
    });

    it("still waits for session validation", () => {
      // Rendering before this resolves lets ProtectedRoute redirect on stale state.
      expect(
        isAppInitReady({
          ...ready,
          isSessionReady: false,
          isAuthReady: false,
          isExamplesFetched: false,
        }),
      ).toBe(false);
    });
  });

  describe("authenticated", () => {
    it("still waits for starter projects, as before", () => {
      // Unchanged on purpose: the templates modal reads them from the store, and opening
      // it against an empty store would look like data loss rather than a slow load.
      expect(isAppInitReady({ ...ready, isExamplesFetched: false })).toBe(
        false,
      );
    });

    it("renders once they have arrived", () => {
      expect(isAppInitReady(ready)).toBe(true);
    });

    it("does not render before the auth check completes", () => {
      expect(isAppInitReady({ ...ready, isAutoLoginComplete: false })).toBe(
        false,
      );
    });

    it("does not render before session validation", () => {
      expect(isAppInitReady({ ...ready, isSessionReady: false })).toBe(false);
    });
  });

  it("requires both gates regardless of authentication", () => {
    for (const isAuthReady of [true, false]) {
      expect(
        isAppInitReady({
          isAutoLoginComplete: false,
          isSessionReady: false,
          isAuthReady,
          isExamplesFetched: true,
        }),
      ).toBe(false);
    }
  });
});
