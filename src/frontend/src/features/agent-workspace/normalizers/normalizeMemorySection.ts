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
  collapsedItems: NormalizedMemoryLedgerRow[],
): NormalizedMemory["safetySummary"] => {
  // Activity counts come from the raw ledger: "writes this run" means writes, and a
  // redacted value stays worth reporting even if its key was later rolled back.
  const writeCount = items.filter((item) => item.operation === "write").length;
  const redactedCount = items.filter(hasRedactedMemoryRow).length;
  // Actionable counts come from the collapsed rows the user is actually looking at.
  // Counting raw rows here read as broken next to the grouped list: "Rollbackable 4"
  // beside two Rollback buttons, because rolled-back duplicates were still counted.
  const rollbackableCount = collapsedItems.filter(
    (item) => item.canRollback,
  ).length;
  const scopeCounts = collapsedItems.reduce(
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

/**
 * Collapse the append-only ledger into one row per remembered key.
 *
 * The backend ledger appends a row every time a key is written, and a rollback
 * appends another carrying a copy of the original's key and value. Rendered raw, one
 * question asked three times and rolled back once becomes four near-identical walls
 * of text, and the reader cannot tell what is actually remembered right now.
 *
 * Grouping keeps the most recent state per key, records how many writes it stands
 * for, and marks the key as rolled back when any later row undid it. The full history
 * is still available in the exported ledger.
 */
const rowTimestamp = (row: NormalizedMemoryLedgerRow): number => {
  const parsed = Date.parse(row.createdAt ?? "");
  return Number.isNaN(parsed) ? 0 : parsed;
};

const collapseByKey = (
  rows: NormalizedMemoryLedgerRow[],
): NormalizedMemoryLedgerRow[] => {
  const groups = new Map<string, NormalizedMemoryLedgerRow>();
  // Tracked separately from the displayed row: a rollback keeps the earlier write as
  // the visible state, but it is still the most recent thing that happened to the key.
  const lastActivityAt = new Map<string, number>();

  for (const row of rows) {
    lastActivityAt.set(
      row.key,
      Math.max(lastActivityAt.get(row.key) ?? 0, rowTimestamp(row)),
    );
    const existing = groups.get(row.key);
    if (!existing) {
      groups.set(row.key, {
        ...row,
        writeCount: row.operation === "rollback" ? 0 : 1,
        rolledBack: row.operation === "rollback",
        // Only a reuse represents a saving. A write's token count is what it cost to
        // produce, which is the opposite, and must never be summed in as savings.
        tokensSaved: row.operation === "reuse" ? row.tokensSaved : undefined,
      });
      continue;
    }

    const isRollback = row.operation === "rollback";
    // A reuse row is a receipt that the stored answer was served again. It updates
    // recency and the badge, but it is not itself a memory: it carries no rollback
    // right and no lifetime of its own, so those must be inherited rather than
    // overwritten. Without this, reusing a memory silently removed the user's ability
    // to revoke it -- the more useful a memory got, the less controllable it became.
    const isReceipt = row.operation === "reuse";
    const rolledBack = existing.rolledBack || isRollback;
    groups.set(row.key, {
      ...(isRollback ? existing : row),
      writeCount: (existing.writeCount ?? 0) + (isRollback ? 0 : 1),
      rolledBack,
      // Revocability belongs to the underlying write, so a receipt keeps whatever the
      // group already had. A rolled-back key must not offer another rollback.
      canRollback:
        !rolledBack && (isReceipt ? existing.canRollback : row.canRollback),
      // Likewise the lifetime: a receipt without its own expiry must not present the
      // memory as permanent.
      expiry: isReceipt && !row.expiresAt ? existing.expiry : row.expiry,
      expiresAt:
        isReceipt && !row.expiresAt ? existing.expiresAt : row.expiresAt,
      // Savings accumulate across every reuse of the same question.
      tokensSaved: isReceipt
        ? (existing.tokensSaved ?? 0) + (row.tokensSaved ?? 0) || undefined
        : existing.tokensSaved,
    });
  }

  // Newest activity first. The API returns the raw ledger in append order, which is
  // right for an exported audit trail but wrong on screen: it buries the question just
  // asked under everything older. Ordering is by the group's most recent row, so a
  // long-standing question that was re-answered a moment ago rises back to the top.
  return [...groups.entries()]
    .sort(([, left], [, right]) => {
      const leftAt = lastActivityAt.get(left.key) ?? 0;
      const rightAt = lastActivityAt.get(right.key) ?? 0;
      return rightAt - leftAt;
    })
    .map(([, row]) => row);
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
      tokensSaved:
        typeof item.tokensSaved === "number" && item.tokensSaved > 0
          ? item.tokensSaved
          : undefined,
      metadata: (record.metadata ?? undefined) as
        | Record<string, unknown>
        | undefined,
    };
  });

  const collapsed = collapseByKey(items);

  return {
    items: collapsed,
    safetySummary: buildMemorySafetySummary(items, collapsed),
  };
};
