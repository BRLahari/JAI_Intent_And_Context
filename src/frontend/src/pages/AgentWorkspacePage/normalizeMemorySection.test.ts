import type { WorkspaceRunMemoryResponse } from "@/controllers/API/queries/workspace";
import { normalizeMemorySection } from "./normalizeMemorySection";

describe("normalizeMemorySection", () => {
  it("normalizes memory rows, protects redacted values, and builds safety counts", () => {
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "tenant-write",
          scope: "tenant",
          operation: "write",
          key: "api_token",
          value: "raw-secret-token",
          redactedValue: "[REDACTED]",
          reason: "Persist safe credential reference",
          expiry: "7 days",
          expiresAt: "2026-06-15T00:00:00Z",
          rollbackAllowed: true,
          createdAt: "2026-06-08T00:00:00Z",
          traceEventId: "trace-1",
          metadata: { redacted: true },
        },
        {
          id: "session-read",
          scope: "session",
          operation: "read",
          key: "topic",
          value: "quarterly planning",
          redactedValue: null,
          reason: null,
          expiry: null,
          rollbackAllowed: false,
          createdAt: "2026-06-08T00:01:00Z",
          traceEventId: null,
        },
        {
          id: "run-write",
          scope: "run",
          operation: "write",
          key: "memory_smoke_code",
          value: "ORCHID-731",
          redactedValue: null,
          reason: "Run scoped memory",
          expiry: null,
          rollbackAllowed: false,
          createdAt: "2026-06-08T00:01:30Z",
          traceEventId: null,
        },
        {
          id: "bad-scope",
          scope: "workspace",
          operation: "read",
          key: "legacy_key",
          value: "legacy value",
          redactedValue: null,
          reason: "Legacy row",
          expiry: null,
          rollbackAllowed: false,
          createdAt: "2026-06-08T00:02:00Z",
          traceEventId: null,
        },
      ],
    } satisfies WorkspaceRunMemoryResponse);

    // Newest activity first: the fixture is in append order, so the assertion runs
    // in reverse. This is what puts the question just asked at the top of the tab.
    expect(normalized?.items).toMatchObject([
      {
        id: "bad-scope",
        scope: "unknown",
        operation: "read",
        displayKey: "legacy_key",
        displayValue: "legacy value",
        displayText: "legacy_key = legacy value",
      },
      {
        id: "run-write",
        scope: "run",
        operation: "write",
        displayKey: "memory_smoke_code",
        displayValue: "ORCHID-731",
      },
      {
        id: "session-read",
        scope: "session",
        operation: "read",
        displayKey: "topic",
        displayValue: "quarterly planning",
      },
      {
        id: "tenant-write",
        scope: "tenant",
        operation: "write",
        key: "api_token",
        displayKey: "api_token",
        displayValue: "[REDACTED]",
        displayText: "api_token = [REDACTED]",
        rollbackAllowed: true,
        canRollback: true,
        metadata: { redacted: true },
      },
    ]);
    const redactedRow = normalized?.items.find(
      (item) => item.key === "api_token",
    );
    expect(redactedRow?.displayValue).not.toContain("raw-secret-token");
    expect(redactedRow?.displayText).not.toContain("raw-secret-token");
    expect(normalized?.safetySummary).toEqual([
      { id: "writes-this-run", label: "Writes this run", value: "2" },
      {
        id: "redacted-count",
        label: "Redacted",
        value: "1",
        tone: "warning",
      },
      {
        id: "rollbackable-count",
        label: "Rollbackable",
        value: "1",
        tone: "default",
      },
      { id: "tenant-scope-count", label: "Tenant scope", value: "1" },
      { id: "session-scope-count", label: "Session scope", value: "1" },
      { id: "user-scope-count", label: "User scope", value: "0" },
      { id: "run-scope-count", label: "Run scope", value: "1" },
    ]);
  });

  it("displays only the key when a memory value is absent", () => {
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "null-value",
          scope: "session",
          operation: "write",
          key: "empty_preference",
          value: null,
          redactedValue: null,
          reason: "No value recorded",
          expiry: null,
          rollbackAllowed: false,
          createdAt: "2026-06-08T00:00:00Z",
          traceEventId: null,
        },
      ],
    });

    expect(normalized?.items[0]).toMatchObject({
      displayKey: "empty_preference",
      displayValue: "—",
      displayText: "empty_preference",
    });
  });

  it("returns undefined without response and falls back to item count when there are no writes", () => {
    expect(normalizeMemorySection(undefined)).toBeUndefined();

    const normalized = normalizeMemorySection({
      items: [
        {
          id: "read-1",
          scope: "user",
          operation: "read",
          key: "preference",
          value: "dark mode",
          redactedValue: null,
          reason: "Read preference",
          expiry: null,
          rollbackAllowed: false,
          createdAt: "2026-06-08T00:00:00Z",
          traceEventId: null,
        },
      ],
    });

    expect(normalized?.safetySummary[0]).toEqual({
      id: "writes-this-run",
      label: "Writes this run",
      value: "1",
    });
  });
  it("collapses repeated writes of the same key into one row", () => {
    // The backend ledger is append-only: asking the same question three times appends
    // three rows. Rendered raw that is three near-identical walls of text and the
    // reader cannot tell what is remembered now.
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "w1",
          scope: "user",
          operation: "write",
          key: "Which SKUs are at highest stockout risk?",
          value: "first answer",
          redactedValue: null,
          reason: "Answer cached",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-08T10:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "w2",
          scope: "user",
          operation: "write",
          key: "Which SKUs are at highest stockout risk?",
          value: "second answer",
          redactedValue: null,
          reason: "Answer cached",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-08T11:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "w3",
          scope: "user",
          operation: "write",
          key: "Which SKUs are at highest stockout risk?",
          value: "third answer",
          redactedValue: null,
          reason: "Answer cached",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-08T12:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
      ],
    });

    expect(normalized?.items).toHaveLength(1);
    expect(normalized?.items[0].writeCount).toBe(3);
    // The newest answer is the one that is actually remembered.
    expect(normalized?.items[0].displayValue).toBe("third answer");
    expect(normalized?.items[0].rolledBack).toBe(false);
    // The safety summary still counts every underlying write, not the collapsed rows.
    expect(
      normalized?.safetySummary.find((item) => item.id === "writes-this-run")
        ?.value,
    ).toBe("3");
  });

  it("marks a key rolled back and stops offering another rollback", () => {
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "w1",
          scope: "user",
          operation: "write",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "Answer cached",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-08T10:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "r1",
          scope: "user",
          operation: "rollback",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "User requested rollback",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: false,
          createdAt: "2026-08-08T11:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
      ],
    });

    expect(normalized?.items).toHaveLength(1);
    expect(normalized?.items[0].rolledBack).toBe(true);
    expect(normalized?.items[0].canRollback).toBe(false);
    // A rollback is a tombstone, not a new memory, so it must not inflate the count.
    expect(normalized?.items[0].writeCount).toBe(1);

    // The Safety panel must agree with the list it sits under: a rolled-back key
    // offers no Rollback button, so it must not be counted as rollbackable, and
    // scope counts reflect the rows on screen rather than raw ledger appends.
    const summary = Object.fromEntries(
      (normalized?.safetySummary ?? []).map((item) => [item.id, item.value]),
    );
    expect(summary["rollbackable-count"]).toBe("0");
    expect(summary["user-scope-count"]).toBe("1");
    expect(summary["writes-this-run"]).toBe("1");
  });
  it("puts the most recent activity first, including re-answered questions", () => {
    // The tab is read top-down to see what just happened. Append order buried the
    // newest question at the bottom.
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "a",
          scope: "user",
          operation: "write",
          key: "asked first",
          value: "v",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T10:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "b",
          scope: "user",
          operation: "write",
          key: "asked second",
          value: "v",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T11:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "c",
          scope: "user",
          operation: "write",
          key: "asked third",
          value: "v",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T12:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
      ],
    });

    expect(normalized?.items.map((item) => item.key)).toEqual([
      "asked third",
      "asked second",
      "asked first",
    ]);
  });

  it("floats an older question back to the top when it is answered again", () => {
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "a1",
          scope: "user",
          operation: "write",
          key: "old question",
          value: "v",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T10:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "b1",
          scope: "user",
          operation: "write",
          key: "newer question",
          value: "v",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T11:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "a2",
          scope: "user",
          operation: "write",
          key: "old question",
          value: "v",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T12:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
      ],
    });

    // Grouped into two rows, and the re-answered one leads because its most recent
    // write is the newest thing in the ledger.
    expect(normalized?.items.map((item) => item.key)).toEqual([
      "old question",
      "newer question",
    ]);
    expect(normalized?.items[0].writeCount).toBe(2);
  });
  it("keeps a memory revocable and dated after it has been reused", () => {
    // A reuse row is a receipt, not a memory: it has no rollback right and no expiry
    // of its own. Letting it overwrite the group stripped the Rollback button and
    // showed "No expiry" -- so the more a memory was used, the less controllable and
    // the more permanent it looked.
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "w",
          scope: "user",
          operation: "write",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "r",
          expiry: "2026-08-09T12:00:00Z",
          expiresAt: "2026-08-09T12:00:00Z",
          rollbackAllowed: true,
          createdAt: "2026-08-09T08:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "r",
          scope: "user",
          operation: "reuse",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: false,
          createdAt: "2026-08-09T09:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
      ],
    });

    expect(normalized?.items).toHaveLength(1);
    const row0 = normalized?.items[0];
    // The badge reflects the most recent event...
    expect(row0?.operation).toBe("reuse");
    // ...but the memory is still revocable and still carries its real lifetime.
    expect(row0?.canRollback).toBe(true);
    expect(row0?.expiresAt).toBe("2026-08-09T12:00:00Z");
  });

  it("still refuses rollback once the key has actually been rolled back", () => {
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "w2",
          scope: "user",
          operation: "write",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "r",
          expiry: "2026-08-09T12:00:00Z",
          expiresAt: "2026-08-09T12:00:00Z",
          rollbackAllowed: true,
          createdAt: "2026-08-09T08:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "rb",
          scope: "user",
          operation: "rollback",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: false,
          createdAt: "2026-08-09T09:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
        {
          id: "r2",
          scope: "user",
          operation: "reuse",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: false,
          createdAt: "2026-08-09T10:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          metadata: {},
        },
      ],
    });

    // A receipt arriving after a rollback must not resurrect the rollback button.
    expect(normalized?.items[0].rolledBack).toBe(true);
    expect(normalized?.items[0].canRollback).toBe(false);
  });
  it("counts only reuses as savings, never the cost of generating an answer", () => {
    // The write's token count is what the answer COST. Summing it as a saving would
    // report a fabricated benefit on a question that has never been reused.
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "w",
          scope: "user",
          operation: "write",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T08:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          tokensSaved: 16000,
          metadata: {},
        },
      ],
    });

    expect(normalized?.items[0].tokensSaved).toBeUndefined();
  });

  it("accumulates savings across every reuse of the same question", () => {
    const normalized = normalizeMemorySection({
      items: [
        {
          id: "w",
          scope: "user",
          operation: "write",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T08:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          tokensSaved: 16000,
          metadata: {},
        },
        {
          id: "r1",
          scope: "user",
          operation: "reuse",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T09:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          tokensSaved: 16000,
          metadata: {},
        },
        {
          id: "r2",
          scope: "user",
          operation: "reuse",
          key: "Which SKUs are at highest stockout risk?",
          value: "an answer",
          redactedValue: null,
          reason: "r",
          expiry: null,
          expiresAt: null,
          rollbackAllowed: true,
          createdAt: "2026-08-09T10:00:00Z",
          traceEventId: null,
          source: "answer_cache",
          tokensSaved: 16000,
          metadata: {},
        },
      ],
    });

    expect(normalized?.items).toHaveLength(1);
    expect(normalized?.items[0].tokensSaved).toBe(32000);
  });
});
