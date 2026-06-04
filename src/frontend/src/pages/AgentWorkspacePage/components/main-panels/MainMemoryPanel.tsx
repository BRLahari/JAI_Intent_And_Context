import type { WorkspaceMemoryLedgerRow as WorkspaceMemoryLedgerResponseRow } from "@/controllers/API/queries/workspace";
import type { WorkspaceTheme } from "../../theme";
import type { AgentWorkspaceRun, MemoryLedgerItem } from "../../types";
import {
  isPresent,
  MainPanelState,
  PanelCard,
  stringifyPanelValue,
} from "./shared";

export type MainMemoryLedgerRow = MemoryLedgerItem & {
  redactedValue?: string | null;
  expiresAt?: string | null;
  rollbackAllowed?: boolean;
  traceEventId?: string | null;
};

export type MainMemoryPanelData = {
  ledgerRows?: MainMemoryLedgerRow[];
  memoryLedger?: MainMemoryLedgerRow[];
  items?: WorkspaceMemoryLedgerResponseRow[];
};

type MainMemoryPanelProps = MainMemoryPanelData & {
  run?: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainMemoryPanelData;
  isLoading?: boolean;
  error?: Error | string | null;
  onRetry?: () => void;
};

function normalizeMemoryRow(
  row: MainMemoryLedgerRow | WorkspaceMemoryLedgerResponseRow,
): MainMemoryLedgerRow {
  return {
    ...row,
    scope:
      row.scope === "tenant" || row.scope === "session" ? row.scope : "user",
    value: row.value ?? "—",
    reason: row.reason ?? "—",
    expiry: row.expiry ?? row.expiresAt ?? "—",
    redactedValue: row.redactedValue ?? undefined,
    expiresAt: row.expiresAt ?? undefined,
    traceEventId: row.traceEventId ?? undefined,
  };
}

function scopeStyle(
  scope: MainMemoryLedgerRow["scope"],
  theme: WorkspaceTheme,
) {
  if (scope === "tenant") {
    return {
      backgroundColor: theme.surfaceBlue,
      borderColor: theme.surfaceBlueBorder,
      color: theme.primary,
    };
  }

  if (scope === "session") {
    return {
      backgroundColor: theme.surfaceGreen,
      borderColor: theme.successBorder,
      color: theme.success,
    };
  }

  return {
    backgroundColor: theme.surfaceMuted,
    borderColor: theme.panelBorder,
    color: theme.textSecondary,
  };
}

export function MainMemoryPanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
  ledgerRows,
  memoryLedger,
}: MainMemoryPanelProps) {
  const resolvedRows = (
    data?.ledgerRows ??
    data?.memoryLedger ??
    data?.items ??
    ledgerRows ??
    memoryLedger ??
    run?.memoryLedger ??
    []
  ).map((row) =>
    normalizeMemoryRow(
      row as MainMemoryLedgerRow | WorkspaceMemoryLedgerResponseRow,
    ),
  );
  const hasData = resolvedRows.length > 0;

  return (
    <MainPanelState
      title="Memory"
      loadingLabel="Loading memory ledger..."
      emptyLabel="Memory ledger rows will appear here when this run records retained context."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
      testId="main-memory-panel"
    >
      <PanelCard
        title="Memory ledger"
        subtitle="Rows show scope, key, stored or redacted value, reason, expiry, and rollback eligibility."
        theme={theme}
        testId="main-memory-panel-ledger"
      >
        <div className="overflow-x-auto">
          <table className="min-w-[760px] w-full border-separate border-spacing-y-1.5">
            <thead>
              <tr>
                {["scope", "key", "value", "reason", "expiry", "rollback"].map(
                  (heading) => (
                    <th
                      key={heading}
                      className="px-2 py-1 text-left text-[11px] font-medium uppercase"
                      style={{ color: theme.textTertiary }}
                    >
                      {heading}
                    </th>
                  ),
                )}
              </tr>
            </thead>
            <tbody>
              {resolvedRows.map((row) => {
                const visibleValue = isPresent(row.redactedValue)
                  ? row.redactedValue
                  : row.value;
                const expiry = row.expiresAt ?? row.expiry;

                return (
                  <tr
                    key={row.id}
                    className="rounded border"
                    style={{
                      backgroundColor: theme.surfaceMuted,
                      borderColor: theme.panelBorder,
                    }}
                  >
                    <td className="px-2 py-2 align-top">
                      <span
                        className="rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase"
                        style={scopeStyle(row.scope, theme)}
                      >
                        {row.scope}
                      </span>
                    </td>
                    <td
                      className="px-2 py-2 align-top font-mono"
                      style={{ color: theme.textPrimary }}
                    >
                      {row.key}
                    </td>
                    <td
                      className="px-2 py-2 align-top"
                      style={{ color: theme.textSecondary }}
                    >
                      {visibleValue}
                    </td>
                    <td
                      className="px-2 py-2 align-top"
                      style={{ color: theme.textSecondary }}
                    >
                      {row.reason}
                    </td>
                    <td
                      className="px-2 py-2 align-top"
                      style={{ color: theme.textTertiary }}
                    >
                      {expiry}
                    </td>
                    <td
                      className="px-2 py-2 align-top"
                      style={{ color: theme.textSecondary }}
                    >
                      {stringifyPanelValue(row.rollbackAllowed ?? false)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </PanelCard>
    </MainPanelState>
  );
}
