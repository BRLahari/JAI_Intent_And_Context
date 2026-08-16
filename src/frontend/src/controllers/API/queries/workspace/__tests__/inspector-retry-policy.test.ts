import { readdirSync, readFileSync } from "fs";
import { join } from "path";

/**
 * Every workspace read query must survive a transient network failure.
 *
 * These queries all disable refetch-on-focus, so nothing asks again once a request fails.
 * With React Query's default policy that means three attempts inside about a second --
 * far too short to outlast a backend restart, or the burst of aborted requests a page
 * refresh produces -- and the tab then sits on "Network Error" until the user clicks
 * Retry or the component happens to remount.
 *
 * Five of these were written without the shared policy while the rest had it, and the
 * tabs they back (Trace, Ops, Raw events, Evidence scopes) were exactly the ones that
 * stayed broken after a refresh. Nothing caught it because the policy was applied by
 * hand, one file at a time. This test is what notices the next omission.
 *
 * It asserts the helpers are *referenced*, not spelled a particular way: these modules
 * differ in whether they let a caller override the policy, and that is a per-module
 * decision rather than something to standardise here.
 */

const QUERY_DIR = join(__dirname, "..");

const readQueryFiles = () =>
  readdirSync(QUERY_DIR)
    .filter((name) => name.endsWith(".ts") && !name.includes(".test."))
    .map((name) => ({
      name,
      source: readFileSync(join(QUERY_DIR, name), "utf8"),
    }))
    // A read query is one that GETs and configures its own refetch behaviour. Mutations
    // and exports are deliberately excluded: retrying a write is not automatically safe.
    .filter(
      ({ source }) =>
        source.includes("api.get") && source.includes("refetchOnWindowFocus"),
    );

describe("workspace read queries", () => {
  it("finds the query modules to check", () => {
    expect(readQueryFiles().length).toBeGreaterThan(5);
  });

  it.each(readQueryFiles().map(({ name }) => name))(
    "%s retries a transient network failure",
    (name) => {
      const source = readFileSync(join(QUERY_DIR, name), "utf8");

      expect(source).toContain("retryOnTransientNetworkError");
      expect(source).toContain("transientNetworkRetryDelay");
    },
  );

  it.each(readQueryFiles().map(({ name }) => name))(
    "%s imports the policy from the shared helper",
    (name) => {
      const source = readFileSync(join(QUERY_DIR, name), "utf8");

      // A local re-implementation would drift from the one the rest of the inspector
      // uses, which is how the backoff window stops matching a real restart.
      expect(source).toContain(
        "@/features/agent-workspace/utils/requestErrors",
      );
    },
  );
});

describe("inspector call sites", () => {
  const HOOK_DIR = join(
    __dirname,
    "../../../../../features/agent-workspace/hooks",
  );

  const readHooks = () =>
    readdirSync(HOOK_DIR)
      .filter((name) => name.endsWith(".ts") && !name.includes(".test."))
      .map((name) => ({
        name,
        source: readFileSync(join(HOOK_DIR, name), "utf8"),
      }));

  /**
   * The policy above is only worth having if a caller does not switch it off.
   *
   * Every inspector query was being called with `retry: false`, and because the hooks
   * spread caller options last, that won -- so the shared policy never ran once in the
   * application. Tabs surfaced the first network blip as a permanent error, which is the
   * bug this whole file exists to prevent recurring.
   *
   * `enabled: false` queries are exempt: they never fetch, so their retry setting is
   * inert, and a genuinely intentional opt-out stays possible by writing it on its own
   * line rather than inline with `enabled`.
   */
  it.each(readHooks().map(({ name }) => name))(
    "%s does not disable retries on a query it enables",
    (name) => {
      const source = readFileSync(join(HOOK_DIR, name), "utf8");
      const offenders = [
        ...source.matchAll(/\{[^{}]*enabled:[^{}]*retry:\s*false[^{}]*\}/g),
      ]
        .map((match) => match[0].replace(/\s+/g, " "))
        .filter((snippet) => !snippet.includes("enabled: false"));

      expect(offenders).toEqual([]);
    },
  );
});
