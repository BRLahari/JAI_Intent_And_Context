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

const MINUTE_MS = 60_000;
const HOUR_MS = 60 * MINUTE_MS;
const DAY_MS = 24 * HOUR_MS;

/**
 * Render a memory row's expiry as time remaining rather than an ISO timestamp.
 *
 * What a reader needs from this column is whether the row is still live and for how
 * much longer, which "2026-08-08T21:42:57.283329Z" does not answer without arithmetic.
 * The absolute value stays available as a tooltip.
 */
export function formatExpiry(
  value: string | null | undefined,
  now: number = Date.now(),
): { label: string; title?: string } {
  const raw = value?.trim();
  if (!raw || raw === "—") {
    return { label: "No expiry" };
  }

  const expiresAt = new Date(raw).getTime();
  if (Number.isNaN(expiresAt)) {
    // Never surface an unparsable backend value as if it were a date.
    return { label: "No expiry" };
  }

  const title = new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(new Date(expiresAt));

  const remaining = expiresAt - now;
  if (remaining <= 0) {
    return { label: "Expired", title };
  }

  // Round ONCE, to whole minutes, then derive hours from that. Rounding minutes
  // independently of hours produced "3h 60m" (and "60m", and "23h 60m") whenever the
  // leftover minutes rounded up to a full hour instead of carrying.
  const totalMinutes = Math.max(1, Math.round(remaining / MINUTE_MS));
  const minutesPerHour = 60;
  const minutesPerDay = 24 * minutesPerHour;

  if (totalMinutes < minutesPerHour) {
    return { label: `Expires in ${totalMinutes}m`, title };
  }
  if (totalMinutes < minutesPerDay) {
    const hours = Math.floor(totalMinutes / minutesPerHour);
    const minutes = totalMinutes % minutesPerHour;
    return {
      label: minutes
        ? `Expires in ${hours}h ${minutes}m`
        : `Expires in ${hours}h`,
      title,
    };
  }
  const days = Math.round(totalMinutes / minutesPerDay);
  return { label: `Expires in ${days} day${days === 1 ? "" : "s"}`, title };
}

/** "16k" reads better than "16037" in a narrow column; exact value goes in a tooltip. */
function formatTokens(tokens: number): string {
  if (tokens >= 1_000_000) {
    return `${(tokens / 1_000_000).toFixed(1)}M`;
  }
  if (tokens >= 1_000) {
    return `${Math.round(tokens / 1_000)}k`;
  }
  return String(tokens);
}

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
  const totalTokensSaved = (memory?.items ?? []).reduce(
    (total, item) => total + (item.tokensSaved ?? 0),
    0,
  );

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
            {totalTokensSaved > 0 ? (
              <p
                className="mt-1 text-[11px] font-medium"
                style={{ color: theme.success }}
                title={`${totalTokensSaved.toLocaleString()} tokens not spent because answers were reused`}
              >
                {formatTokens(totalTokensSaved)} tokens saved by reuse
              </p>
            ) : null}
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
                    <div className="min-w-0">
                      {/* What was remembered leads. The answer itself already exists
                          in the conversation, so it is a clamped hint for recognising
                          which answer this row refers to, not a second copy of it. */}
                      <p
                        className="text-[12px] font-medium"
                        style={{
                          color: item.rolledBack
                            ? theme.textTertiary
                            : theme.textPrimary,
                          textDecoration: item.rolledBack
                            ? "line-through"
                            : undefined,
                        }}
                      >
                        {item.displayKey}
                      </p>
                      {item.displayValue && item.displayValue !== "—" ? (
                        <p
                          className="mt-0.5 line-clamp-2 text-[11px]"
                          style={{ color: theme.textTertiary }}
                          title={item.displayValue}
                        >
                          {item.displayValue}
                        </p>
                      ) : null}
                    </div>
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
                        item.rolledBack ? "Rolled back" : null,
                        (item.writeCount ?? 0) > 1
                          ? `Answered ${item.writeCount} times`
                          : null,
                        item.tokensSaved
                          ? `Saved ${formatTokens(item.tokensSaved)} tokens`
                          : null,
                        item.reason,
                        item.source ? `Source: ${item.source}` : null,
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </span>
                    <span
                      className="shrink-0 text-[11px]"
                      style={{ color: theme.textTertiary }}
                      title={formatExpiry(item.expiry).title}
                    >
                      {formatExpiry(item.expiry).label}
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
      <div className="flex items-center justify-between gap-3">
        {actionError ? (
          <p className="text-[11px]" style={{ color: theme.error }}>
            {actionError}
          </p>
        ) : (
          <span />
        )}
        {/* Export ledger hidden for now: not needed in the current UI. The whole
            chain behind it stays wired (onExportMemoryLedger prop, the container's
            handleExportMemoryLedger, the export API hook and the backend
            /memory/export endpoint), so restoring it is uncommenting this block.
        <button
          type="button"
          aria-label="Export memory ledger"
          className="shrink-0 rounded-md border px-3 py-1.5 text-[11px] disabled:cursor-not-allowed disabled:opacity-60"
          style={{
            borderColor: theme.panelBorder,
            color: theme.textSecondary,
          }}
          disabled={!onExportMemoryLedger || actionState?.isExporting === true}
          onClick={onExportMemoryLedger}
          title={onExportMemoryLedger ? "Export memory ledger" : undefined}
        >
          {actionState?.isExporting ? "Exporting…" : "Export ledger"}
        </button>
        */}
      </div>
    </section>
  );
}
