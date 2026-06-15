import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun, TraceEvent } from "../types";

function toStatus(level: TraceEvent["level"]) {
  if (level === "error") return "error";
  if (level === "warning") return "warning";
  return "ok";
}

type TraceRawEventsProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  isLoading?: boolean;
  error?: Error | string | null;
  onRetry?: () => void;
};

function getErrorMessage(error: Error | string | null | undefined) {
  if (error instanceof Error) {
    return error.message || "Failed to load raw events.";
  }

  return error || "Failed to load raw events.";
}

export function TraceRawEvents({
  run,
  theme,
  isLoading = false,
  error = null,
  onRetry,
}: TraceRawEventsProps) {
  const hasError = error !== null && error !== undefined;
  const hasEvents = run.traceEvents.length > 0;

  return (
    <div
      className="h-full min-h-0 overflow-auto px-3 py-2 text-xs"
      style={{ color: theme.textSecondary }}
    >
      <div className="min-w-[720px]">
        <table className="w-full border-separate border-spacing-y-1.5">
          <thead>
            <tr>
              <th
                className="px-2 py-1 text-left text-xs font-medium"
                style={{ color: theme.textTertiary }}
              >
                time
              </th>
              <th
                className="px-2 py-1 text-left text-xs font-medium"
                style={{ color: theme.textTertiary }}
              >
                event
              </th>
              <th
                className="px-2 py-1 text-left text-xs font-medium"
                style={{ color: theme.textTertiary }}
              >
                detail
              </th>
              <th
                className="px-2 py-1 text-left text-xs font-medium"
                style={{ color: theme.textTertiary }}
              >
                status
              </th>
            </tr>
          </thead>
          <tbody>
            {isLoading ? (
              <tr>
                <td
                  colSpan={4}
                  className="px-2 py-6 text-center"
                  data-testid="trace-raw-events-loading"
                  style={{ color: theme.textSecondary }}
                >
                  Loading raw events...
                </td>
              </tr>
            ) : hasError ? (
              <tr>
                <td
                  colSpan={4}
                  className="px-2 py-6 text-center"
                  data-testid="trace-raw-events-error"
                  style={{ color: theme.textSecondary }}
                >
                  <div className="flex flex-col items-center gap-2">
                    <p style={{ color: theme.error }}>
                      {getErrorMessage(error)}
                    </p>
                    <button
                      type="button"
                      className="rounded-full border px-3 py-1 text-xs font-semibold"
                      onClick={() => onRetry?.()}
                      style={{
                        borderColor: theme.error,
                        color: theme.error,
                        backgroundColor: theme.surfaceError,
                      }}
                    >
                      Retry
                    </button>
                  </div>
                </td>
              </tr>
            ) : !hasEvents ? (
              <tr>
                <td
                  colSpan={4}
                  className="px-2 py-6 text-center"
                  data-testid="trace-raw-events-empty"
                  style={{ color: theme.textTertiary }}
                >
                  No raw events available.
                </td>
              </tr>
            ) : (
              run.traceEvents.map((event) => {
                const status = toStatus(event.level);
                const statusStyle =
                  status === "error"
                    ? {
                        backgroundColor: theme.surfaceError,
                        borderColor: theme.surfaceErrorBorder,
                        color: theme.error,
                      }
                    : status === "warning"
                      ? {
                          backgroundColor: theme.surfaceWarning,
                          borderColor: theme.warningBorder,
                          color: theme.warning,
                        }
                      : {
                          backgroundColor: theme.surfaceGreen,
                          borderColor: theme.successBorder,
                          color: theme.success,
                        };

                return (
                  <tr
                    key={event.id}
                    className="rounded border"
                    style={{
                      borderColor: theme.panelBorder,
                      backgroundColor: theme.surfaceMuted,
                    }}
                  >
                    <td
                      className="px-2 py-1.5 align-top font-mono"
                      style={{ color: theme.textMuted }}
                    >
                      {event.timestamp}
                    </td>
                    <td
                      className="px-2 py-1.5 align-top font-mono"
                      style={{ color: theme.textPrimary }}
                    >
                      {event.laneId}
                    </td>
                    <td
                      className="px-2 py-1.5 align-top"
                      style={{ color: theme.textSecondary }}
                    >
                      {event.message}
                    </td>
                    <td className="px-2 py-1.5 align-top">
                      <span
                        className="rounded-full border px-2 py-0.5 text-[11px] font-semibold"
                        style={statusStyle}
                      >
                        {status}
                      </span>
                    </td>
                  </tr>
                );
              })
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
