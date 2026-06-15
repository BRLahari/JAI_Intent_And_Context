import type { ReactNode } from "react";
import type { WorkspaceTheme } from "../theme";

function InspectorStateCard({
  title,
  message,
  theme,
  testId,
  tone = "default",
  action,
}: {
  title: string;
  message: string;
  theme: WorkspaceTheme;
  testId: string;
  tone?: "default" | "error";
  action?: ReactNode;
}) {
  const titleColor = tone === "error" ? theme.error : theme.textTertiary;
  const borderColor =
    tone === "error" ? theme.surfaceErrorBorder : theme.panelBorder;

  return (
    <section
      className="flex min-h-[220px] items-center justify-center rounded-lg border px-4 py-8 text-center"
      data-testid={testId}
      style={{
        backgroundColor: theme.surface,
        borderColor,
        boxShadow: theme.shadowSoft,
      }}
    >
      <div className="max-w-[260px]">
        <p
          className="text-[11px] font-semibold uppercase tracking-[0.12em]"
          style={{ color: titleColor }}
        >
          {title}
        </p>
        <p className="mt-2 text-sm" style={{ color: theme.textSecondary }}>
          {message}
        </p>
        {action ? <div className="mt-4">{action}</div> : null}
      </div>
    </section>
  );
}

export function InspectorSectionSkeleton({
  title,
  theme,
}: {
  title: string;
  theme: WorkspaceTheme;
}) {
  return (
    <section
      className="space-y-3 rounded-lg border p-4"
      data-testid="inspector-section-loading"
      style={{
        backgroundColor: theme.surface,
        borderColor: theme.panelBorder,
        boxShadow: theme.shadowSoft,
      }}
    >
      <p
        className="text-[11px] font-semibold uppercase tracking-[0.12em]"
        style={{ color: theme.textTertiary }}
      >
        {title}
      </p>
      {[0, 1, 2].map((item) => (
        <div
          key={item}
          className="h-12 animate-pulse rounded-md"
          style={{ backgroundColor: theme.surfaceMuted }}
        />
      ))}
    </section>
  );
}

export function InspectorSectionError({
  title,
  error,
  onRetry,
  theme,
}: {
  title: string;
  error?: Error | string | null;
  onRetry?: () => void;
  theme: WorkspaceTheme;
}) {
  const message =
    typeof error === "string"
      ? error
      : error?.message || "Unable to load inspector data.";

  return (
    <InspectorStateCard
      title={title}
      message={message}
      theme={theme}
      testId="inspector-section-error"
      tone="error"
      action={
        onRetry ? (
          <button
            type="button"
            className="rounded-md px-3 py-1.5 text-xs font-semibold"
            style={{
              backgroundColor: theme.primaryStrong,
              color: theme.pageBg,
            }}
            onClick={onRetry}
          >
            Retry
          </button>
        ) : undefined
      }
    />
  );
}

export function InspectorSectionEmpty({
  title,
  message = "No data is available for this inspector section yet.",
  theme,
}: {
  title: string;
  message?: string;
  theme: WorkspaceTheme;
}) {
  return (
    <InspectorStateCard
      title={title}
      message={message}
      theme={theme}
      testId="inspector-section-empty"
    />
  );
}

export function InspectorLocalShellState({ theme }: { theme: WorkspaceTheme }) {
  return (
    <InspectorSectionEmpty
      title="Local shell"
      message="Run data will appear after first execution."
      theme={theme}
    />
  );
}

export function InspectorNoSessionState({ theme }: { theme: WorkspaceTheme }) {
  return (
    <InspectorSectionEmpty
      title="No session selected"
      message="Select a run or create a local workspace shell to inspect run details."
      theme={theme}
    />
  );
}
