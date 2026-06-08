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

    expect(normalized?.items).toMatchObject([
      {
        id: "tenant-write",
        scope: "tenant",
        operation: "write",
        key: "api_token",
        displayValue: "[REDACTED]",
        rollbackAllowed: true,
        canRollback: true,
        metadata: { redacted: true },
      },
      {
        id: "session-read",
        scope: "session",
        operation: "read",
        displayValue: "quarterly planning",
      },
      {
        id: "bad-scope",
        scope: "unknown",
        operation: "read",
        displayValue: "legacy value",
      },
    ]);
    expect(normalized?.items[0]).not.toMatchObject({
      displayValue: "raw-secret-token",
    });
    expect(normalized?.safetySummary).toEqual([
      { id: "writes-this-run", label: "Writes this run", value: "1" },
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
    ]);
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
});
