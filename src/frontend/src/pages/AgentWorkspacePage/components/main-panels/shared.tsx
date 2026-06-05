import type { ReactNode } from "react";
import type { WorkspaceTheme } from "../../theme";

export type MainPanelStateProps = {
  title: string;
  loadingLabel: string;
  emptyLabel?: string;
  theme: WorkspaceTheme;
  isLoading?: boolean;
  error?: Error | string | null;
  onRetry?: () => void;
  hasData?: boolean;
  testId: string;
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
  testId,
  children,
}: MainPanelStateProps) {
  const errorMessage =
    typeof error === "string"
      ? error
      : error?.message || "Unable to load panel data.";

  if (isLoading) {
    return (
      <section
        className="flex min-h-0 flex-1 items-center justify-center px-6 py-10"
        data-testid={testId}
        style={{ backgroundColor: theme.pageBg }}
      >
        <div
          className="rounded-2xl border px-6 py-5 text-center shadow-sm"
          data-testid={`${testId}-loading`}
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
        data-testid={testId}
        style={{ backgroundColor: theme.pageBg }}
      >
        <div
          className="max-w-[520px] rounded-2xl border px-6 py-5 text-center shadow-sm"
          data-testid={`${testId}-error`}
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
            {errorMessage}
          </p>
          {onRetry ? (
            <button
              type="button"
              className="mt-4 rounded-md px-3 py-1.5 text-xs font-semibold"
              data-testid={`${testId}-retry`}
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
        data-testid={testId}
        style={{ backgroundColor: theme.pageBg }}
      >
        <div
          className="max-w-[520px] rounded-2xl border px-6 py-5 text-center shadow-sm"
          data-testid={`${testId}-empty`}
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
      data-testid={testId}
      style={{ backgroundColor: theme.pageBg }}
    >
      <div data-testid={`${testId}-data`}>{children}</div>
    </section>
  );
}

export function PanelCard({
  title,
  subtitle,
  theme,
  testId,
  children,
}: {
  title: string;
  subtitle?: string;
  theme: WorkspaceTheme;
  testId?: string;
  children: ReactNode;
}) {
  return (
    <article
      className="rounded-lg border p-4 text-xs"
      data-testid={testId}
      style={{
        backgroundColor: theme.surface,
        borderColor: theme.panelBorder,
        boxShadow: theme.shadowSoft,
      }}
    >
      <h3
        className="text-[13px] font-semibold"
        style={{ color: theme.textPrimary }}
      >
        {title}
      </h3>
      {subtitle ? (
        <p className="mt-1 text-[11px]" style={{ color: theme.textTertiary }}>
          {subtitle}
        </p>
      ) : null}
      <div className="mt-3">{children}</div>
    </article>
  );
}

export function KeyValueGrid({
  items,
  theme,
}: {
  items: Array<{ label: string; value: ReactNode }>;
  theme: WorkspaceTheme;
}) {
  return (
    <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
      {items.map((item) => (
        <div
          key={item.label}
          className="rounded-md border p-2"
          style={{
            backgroundColor: theme.surfaceMuted,
            borderColor: theme.panelBorder,
          }}
        >
          <p className="text-[11px]" style={{ color: theme.textTertiary }}>
            {item.label}
          </p>
          <p
            className="mt-1 text-sm font-semibold"
            style={{ color: theme.textPrimary }}
          >
            {item.value}
          </p>
        </div>
      ))}
    </div>
  );
}

export function FieldList({
  items,
  theme,
}: {
  items: Array<{ label: string; value: ReactNode }>;
  theme: WorkspaceTheme;
}) {
  return (
    <dl className="space-y-1.5">
      {items.map((item) => (
        <div key={item.label} className="flex justify-between gap-3">
          <dt className="text-[11px]" style={{ color: theme.textTertiary }}>
            {item.label}
          </dt>
          <dd
            className="text-right text-[11px] font-medium"
            style={{ color: theme.textPrimary }}
          >
            {item.value}
          </dd>
        </div>
      ))}
    </dl>
  );
}

export function isPresent(value: unknown) {
  return value !== undefined && value !== null && value !== "";
}

export function stringifyPanelValue(value: unknown) {
  if (typeof value === "boolean") {
    return value ? "Yes" : "No";
  }

  if (typeof value === "number" || typeof value === "string") {
    return value;
  }

  if (value === null || value === undefined) {
    return "—";
  }

  return JSON.stringify(value);
}
