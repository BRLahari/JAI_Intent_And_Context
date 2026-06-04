import type { ReactNode } from "react";
import type { WorkspaceTheme } from "../../theme";

type MainPanelStateProps = {
  title: string;
  loadingLabel: string;
  emptyLabel?: string;
  theme: WorkspaceTheme;
  isLoading?: boolean;
  error?: Error | null;
  onRetry?: () => void;
  hasData?: boolean;
  children: ReactNode;
};

export function MainPanelState({
  title,
  loadingLabel,
  emptyLabel = "No data is available for this panel yet.",
  theme,
  isLoading = false,
  error = null,
  onRetry,
  hasData = true,
  children,
}: MainPanelStateProps) {
  if (isLoading) {
    return (
      <section
        className="flex min-h-0 flex-1 items-center justify-center px-6 py-10"
        style={{ backgroundColor: theme.pageBg }}
      >
        <div
          className="rounded-2xl border px-6 py-5 text-center shadow-sm"
          style={{
            backgroundColor: theme.panelBg,
            borderColor: theme.panelBorder,
          }}
        >
          <p
            className="text-[11px] font-semibold uppercase tracking-[0.12em]"
            style={{ color: theme.textTertiary }}
          >
            {title}
          </p>
          <p className="mt-2 text-sm" style={{ color: theme.textSecondary }}>
            {loadingLabel}
          </p>
        </div>
      </section>
    );
  }

  if (error) {
    return (
      <section
        className="flex min-h-0 flex-1 items-center justify-center px-6 py-10"
        style={{ backgroundColor: theme.pageBg }}
      >
        <div
          className="max-w-[520px] rounded-2xl border px-6 py-5 text-center shadow-sm"
          style={{
            backgroundColor: theme.panelBg,
            borderColor: theme.surfaceErrorBorder,
          }}
        >
          <p
            className="text-[11px] font-semibold uppercase tracking-[0.12em]"
            style={{ color: theme.error }}
          >
            {title}
          </p>
          <p className="mt-2 text-sm" style={{ color: theme.textSecondary }}>
            {error.message || "Unable to load panel data."}
          </p>
          {onRetry ? (
            <button
              type="button"
              className="mt-4 rounded-md px-3 py-1.5 text-xs font-semibold"
              style={{
                backgroundColor: theme.primaryStrong,
                color: theme.pageBg,
              }}
              onClick={onRetry}
            >
              Retry
            </button>
          ) : null}
        </div>
      </section>
    );
  }

  if (!hasData) {
    return (
      <section
        className="flex min-h-0 flex-1 items-center justify-center px-6 py-10"
        style={{ backgroundColor: theme.pageBg }}
      >
        <div
          className="max-w-[520px] rounded-2xl border px-6 py-5 text-center shadow-sm"
          style={{
            backgroundColor: theme.panelBg,
            borderColor: theme.panelBorder,
          }}
        >
          <p
            className="text-[11px] font-semibold uppercase tracking-[0.12em]"
            style={{ color: theme.textTertiary }}
          >
            {title}
          </p>
          <p className="mt-2 text-sm" style={{ color: theme.textSecondary }}>
            {emptyLabel}
          </p>
        </div>
      </section>
    );
  }

  return (
    <section
      className="min-h-0 flex-1 overflow-y-auto px-4 py-4"
      style={{ backgroundColor: theme.pageBg }}
    >
      {children}
    </section>
  );
}
