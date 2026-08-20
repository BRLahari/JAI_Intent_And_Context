/**
 * Where to send someone once they have logged in: back to the page they asked for.
 *
 * `PlaygroundAuthGate` guards two routes -- `/playground/:id/` and `/workspace/:id/` --
 * but its redirect target was hardcoded to the playground. Sharing a workspace link with
 * someone logged out sent them to login and then dropped them on the playground, a
 * different page entirely, with nothing to indicate the destination had been swapped.
 * Both routes carry an `:id`, so the hardcoded path produced a perfectly valid URL for
 * the wrong page.
 *
 * Lives apart from the gate so it can be tested without pulling the component's asset
 * imports into the test runner.
 */
export function loginRedirectTarget(pathname: string, search = ""): string {
  // Percent-encoded because it travels as a query parameter: an unencoded `search` of its
  // own would terminate the `redirect` value at its first `&` and silently drop the rest.
  return `/login?redirect=${encodeURIComponent(`${pathname}${search}`)}`;
}
