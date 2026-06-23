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

    expect(normalized?.items).toMatchObject([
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
      {
        id: "session-read",
        scope: "session",
        operation: "read",
        displayKey: "topic",
        displayValue: "quarterly planning",
        displayText: "topic = quarterly planning",
      },
      {
        id: "run-write",
        scope: "run",
        operation: "write",
        displayKey: "memory_smoke_code",
        displayValue: "ORCHID-731",
        displayText: "memory_smoke_code = ORCHID-731",
      },
      {
        id: "bad-scope",
        scope: "unknown",
        operation: "read",
        displayKey: "legacy_key",
        displayValue: "legacy value",
        displayText: "legacy_key = legacy value",
      },
    ]);
    expect(normalized?.items[0].displayValue).not.toContain("raw-secret-token");
    expect(normalized?.items[0].displayText).not.toContain("raw-secret-token");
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
});
