import type { WorkspaceRunMemoryResponse } from "@/controllers/API/queries/workspace";
import type {
  NormalizedMemory,
  NormalizedMemoryLedgerRow,
} from "../contracts/agentWorkspaceRun";

const EMPTY_LABEL = "—";

const asString = (value: unknown, fallback = EMPTY_LABEL) =>
  typeof value === "string" && value.trim() ? value : fallback;

const asRecord = (value: unknown): Record<string, unknown> =>
  value && typeof value === "object" ? (value as Record<string, unknown>) : {};

const asMemoryScope = (value: unknown): NormalizedMemoryLedgerRow["scope"] => {
  if (
    value === "user" ||
    value === "session" ||
    value === "tenant" ||
    value === "run"
  ) {
    return value;
  }
  return "unknown";
};

const getSafeMemoryDisplayValue = (item: {
  value?: string | null;
  redactedValue?: string | null;
}) => {
  // Security: never display value when redactedValue is provided.
  if (typeof item.redactedValue === "string") {
    return item.redactedValue.trim() ? item.redactedValue : EMPTY_LABEL;
  }

  return asString(item.value);
};

const hasRedactedMemoryRow = (row: NormalizedMemoryLedgerRow): boolean =>
  typeof row.redactedValue === "string" ||
  [
    row.metadata?.redacted,
    row.metadata?.isRedacted,
    row.metadata?.sensitive,
    row.metadata?.containsPii,
  ].some((flag) => flag === true);

const buildMemorySafetySummary = (
  items: NormalizedMemoryLedgerRow[],
): NormalizedMemory["safetySummary"] => {
  const writeCount = items.filter((item) => item.operation === "write").length;
  const redactedCount = items.filter(hasRedactedMemoryRow).length;
  const rollbackableCount = items.filter((item) => item.canRollback).length;
  const scopeCounts = items.reduce(
    (counts, item) => ({
      ...counts,
      [item.scope]: counts[item.scope] + 1,
    }),
    { tenant: 0, session: 0, user: 0, run: 0, unknown: 0 },
  );

  return [
    {
      id: "writes-this-run",
      label: "Writes this run",
      value: String(writeCount > 0 ? writeCount : items.length),
    },
    {
      id: "redacted-count",
      label: "Redacted",
      value: String(redactedCount),
      tone: redactedCount > 0 ? "warning" : "success",
    },
    {
      id: "rollbackable-count",
      label: "Rollbackable",
      value: String(rollbackableCount),
      tone: rollbackableCount > 0 ? "default" : "warning",
    },
    {
      id: "tenant-scope-count",
      label: "Tenant scope",
      value: String(scopeCounts.tenant),
    },
    {
      id: "session-scope-count",
      label: "Session scope",
      value: String(scopeCounts.session),
    },
    {
      id: "user-scope-count",
      label: "User scope",
      value: String(scopeCounts.user),
    },
    {
      id: "run-scope-count",
      label: "Run scope",
      value: String(scopeCounts.run),
    },
  ];
};

export const normalizeMemorySection = (
  response?: WorkspaceRunMemoryResponse,
): NormalizedMemory | undefined => {
  if (!response) {
    return undefined;
  }

  const items = response.items.map((item, index): NormalizedMemoryLedgerRow => {
    const record = asRecord(item);
    const rollbackAllowed = item.rollbackAllowed === true;
    const displayKey = asString(item.key);
    const displayValue = getSafeMemoryDisplayValue(item);
    const displayText =
      displayValue === EMPTY_LABEL
        ? displayKey
        : `${displayKey} = ${displayValue}`;

    return {
      id: asString(item.id, `memory-${index}`),
      scope: asMemoryScope(item.scope),
      operation: asString(item.operation, "write").toLowerCase(),
      key: displayKey,
      displayKey,
      displayValue,
      displayText,
      redactedValue: item.redactedValue,
      reason: asString(item.reason),
      expiry: asString(item.expiry ?? item.expiresAt),
      expiresAt: item.expiresAt,
      rollbackAllowed,
      canRollback: rollbackAllowed,
      createdAt: asString(item.createdAt),
      traceEventId: item.traceEventId,
      source: asString(item.source, ""),
      metadata: (record.metadata ?? undefined) as
        | Record<string, unknown>
        | undefined,
    };
  });

  return {
    items,
    safetySummary: buildMemorySafetySummary(items),
  };
};
