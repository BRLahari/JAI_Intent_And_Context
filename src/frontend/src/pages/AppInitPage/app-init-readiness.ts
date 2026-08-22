/**
 * Whether `AppInitPage` may render its route yet.
 *
 * `basic_examples` returns every starter project in full. On an instance with a couple of
 * hundred flows that is close to a megabyte, and the page used to block on it
 * unconditionally -- including on `/login`, which is nested under `AppInitPage` and has no
 * use for starter projects. An unauthenticated visitor therefore waited for a payload they
 * could not see, four times over, before the login form appeared. Found in use: a 35-second
 * login page, with the four requests queueing at 1.02s, 2.29s, 11.40s and 21.14s behind a
 * single Langflow worker.
 *
 * The query is now gated on authentication like every other authenticated query on that
 * page. That alone would deadlock the loading overlay: a disabled react-query never
 * fetches, so `isFetched` stays false forever and the old `isReady` would never turn true.
 * The two changes only work together -- require examples when they are actually being
 * fetched, and not otherwise.
 */
export function isAppInitReady({
  isAutoLoginComplete,
  isSessionReady,
  isAuthReady,
  isExamplesFetched,
}: {
  isAutoLoginComplete: boolean;
  isSessionReady: boolean;
  isAuthReady: boolean;
  isExamplesFetched: boolean;
}): boolean {
  if (!isAutoLoginComplete || !isSessionReady) {
    return false;
  }
  // Authenticated: keep the previous behaviour and wait, so the templates modal is never
  // opened against an empty store. Unauthenticated: nothing is fetching, so nothing to wait for.
  return isAuthReady ? isExamplesFetched : true;
}
