import type { WorkspaceTheme } from "../theme";
import type {
  InspectorQuerySection,
  InspectorSessionState,
  NormalizedMemory,
  NormalizedMemoryLedgerRow,
} from "../types";
import {
  InspectorSectionEmpty,
  InspectorSectionError,
  InspectorSectionSkeleton,
} from "./InspectorSectionState";

const DEFAULT_MEMORY_ROLLBACK_REASON = "User requested rollback from inspector";

function scopeStyle(
  scope: NormalizedMemoryLedgerRow["scope"],
  theme: WorkspaceTheme,
) {
  if (scope === "user")
    return {
      backgroundColor: theme.surfaceGreen,
      borderColor: theme.successBorder,
      color: theme.success,
    };
  if (scope === "session" || scope === "run")
    return {
      backgroundColor: theme.surfaceBlue,
      borderColor: theme.surfaceBlueBorder,
      color: theme.traceBlue,
    };
  return {
    backgroundColor: theme.surfaceWarning,
    borderColor: theme.warningBorder,
    color: theme.warning,
  };
}

export function MemorySection({
  section,
  theme,
  actionState,
  onRollbackMemoryRow,
  onExportMemoryLedger,
  sessionState,
}: {
  section: InspectorQuerySection<NormalizedMemory>;
  theme: WorkspaceTheme;
  actionState?: {
    isRollingBack?: boolean;
    rollingBackMemoryEntryId?: string | null;
    isExporting?: boolean;
    error?: Error | string | null;
  };
  onRollbackMemoryRow?: (rowId: string, reason: string) => void;
  onExportMemoryLedger?: () => void;
  sessionState?: InspectorSessionState;
}) {
  const actionError =
    typeof actionState?.error === "string"
      ? actionState.error
      : actionState?.error?.message;

  if (sessionState === "local-shell" || sessionState === "none") {
    return (
      <InspectorSectionEmpty
        title="Memory"
        message="Run data will appear after first execution."
        theme={theme}
      />
    );
  }

  if (section.isLoading) {
    return <InspectorSectionSkeleton title="Memory" theme={theme} />;
  }

  if (section.error) {
    return (
      <InspectorSectionError
        title="Memory"
        error={section.error}
        onRetry={section.onRetry}
        theme={theme}
      />
    );
  }

  const memory = section.data;

  if (!memory || memory.items.length === 0) {
    return <InspectorSectionEmpty title="Memory" theme={theme} />;
  }

  return (
    <section className="space-y-3 text-xs">
      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3
              className="text-[13px] font-semibold"
              style={{ color: theme.textPrimary }}
            >
              Memory ledger
            </h3>
            <p
              className="mt-1 text-[11px]"
              style={{ color: theme.textTertiary }}
            >
              Every write is logged with reason and scope. You can rollback any
              row.
            </p>
          </div>
          {section.isFetching ? (
            <span
              className="rounded-full px-2 py-0.5 text-[10px] uppercase"
              style={{
                backgroundColor: theme.surfaceMuted,
                color: theme.textTertiary,
              }}
            >
              Refreshing
            </span>
          ) : null}
        </div>
        <div className="mt-2">
          {memory.items.map((item, idx) => {
            const safeDisplayText = item.displayText;
            const isTargetRowRollingBack =
              actionState?.rollingBackMemoryEntryId === item.id;

            return (
              <div key={item.id}>
                {idx > 0 ? (
                  <div
                    className="h-px"
                    style={{ backgroundColor: theme.panelBorder }}
                  />
                ) : null}
                <div className="py-2">
                  <div className="flex items-start justify-between gap-2">
                    <p
                      className="text-[12px]"
                      style={{ color: theme.textPrimary }}
                    >
                      {safeDisplayText}
                    </p>
                    <div className="flex shrink-0 gap-1">
                      <span
                        className="rounded-full border px-2 py-0.5 text-[10px] uppercase"
                        style={scopeStyle(item.scope, theme)}
                      >
                        {item.scope}
                      </span>
                      <span
                        className="rounded-full border px-2 py-0.5 text-[10px] uppercase"
                        style={{
                          borderColor: theme.panelBorder,
                          color: theme.textTertiary,
                        }}
                      >
                        {item.operation}
                      </span>
                    </div>
                  </div>
                  <div className="mt-1 flex justify-between gap-3">
                    <span
                      className="text-[11px]"
                      style={{ color: theme.textTertiary }}
                    >
                      {[
                        item.reason,
                        item.source ? `Source: ${item.source}` : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                    <span
                      className="shrink-0 text-[11px]"
                      style={{ color: theme.textTertiary }}
                    >
                      {item.expiry}
                    </span>
                  </div>
                  {item.canRollback && onRollbackMemoryRow ? (
                    <button
                      type="button"
                      aria-label="Rollback memory row"
                      className="mt-2 rounded-md border px-2 py-1 text-[11px] disabled:cursor-not-allowed disabled:opacity-60"
                      style={{
                        borderColor: theme.panelBorder,
                        color: theme.textSecondary,
                      }}
                      disabled={actionState?.isRollingBack === true}
                      onClick={() =>
                        onRollbackMemoryRow(
                          item.id,
                          DEFAULT_MEMORY_ROLLBACK_REASON,
                        )
                      }
                    >
                      {isTargetRowRollingBack ? "Rolling back…" : "Rollback"}
                    </button>
                  ) : null}
                </div>
              </div>
            );
          })}
        </div>
      </article>
      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <h3
          className="text-[13px] font-semibold"
          style={{ color: theme.textPrimary }}
        >
          Safety
        </h3>
        <div
          className="mt-2 h-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
        <div className="mt-2 space-y-1.5">
          {memory.safetySummary.map((item) => (
            <div key={item.id} className="flex justify-between gap-3">
              <span style={{ color: theme.textTertiary }}>{item.label}</span>
              <span
                style={{
                  color:
                    item.tone === "success"
                      ? theme.success
                      : item.tone === "warning"
                        ? theme.warning
                        : theme.textPrimary,
                }}
              >
                {item.value}
              </span>
            </div>
          ))}
        </div>
        {actionError ? (
          <p className="mt-3 text-[11px]" style={{ color: theme.error }}>
            {actionError}
          </p>
        ) : null}
        <div className="mt-3 flex gap-2">
          <button
            type="button"
            aria-label="Export memory ledger"
            className="rounded-md border px-3 py-1.5 text-[11px] disabled:cursor-not-allowed disabled:opacity-60"
            style={{
              borderColor: theme.panelBorder,
              color: theme.textSecondary,
            }}
            disabled={
              !onExportMemoryLedger || actionState?.isExporting === true
            }
            onClick={onExportMemoryLedger}
            title={onExportMemoryLedger ? "Export memory ledger" : undefined}
          >
            {actionState?.isExporting ? "Exporting…" : "Export ledger"}
          </button>
        </div>
      </article>
    </section>
  );
}
