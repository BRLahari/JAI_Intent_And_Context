import type {
  InspectorQuerySection,
  NormalizedEvidence,
  NormalizedEvidenceSourceRow,
} from "../types";
import type { WorkspaceTheme } from "../theme";

function EvidenceStateCard({
  title,
  message,
  theme,
  testId,
  tone = "default",
  onRetry,
}: {
  title: string;
  message: string;
  theme: WorkspaceTheme;
  testId: string;
  tone?: "default" | "error";
  onRetry?: () => void;
}) {
  const titleColor = tone === "error" ? theme.error : theme.textTertiary;
  const borderColor =
    tone === "error" ? theme.surfaceErrorBorder : theme.panelBorder;

  return (
    <section
      className="rounded-lg border p-4 text-xs"
      data-testid={testId}
      style={{
        backgroundColor: theme.surface,
        borderColor,
        boxShadow: theme.shadowSoft,
      }}
    >
      <p
        className="text-[11px] font-semibold uppercase tracking-[0.12em]"
        style={{ color: titleColor }}
      >
        {title}
      </p>
      <p className="mt-2 text-sm" style={{ color: theme.textSecondary }}>
        {message}
      </p>
      {onRetry ? (
        <button
          type="button"
          className="mt-3 rounded-md px-3 py-1.5 text-xs font-semibold focus:outline-none focus:ring-2 focus:ring-offset-2"
          style={{
            backgroundColor: theme.primaryStrong,
            color: theme.pageBg,
            outlineColor: theme.primaryStrong,
          }}
          onClick={onRetry}
        >
          Retry
        </button>
      ) : null}
    </section>
  );
}

function EvidenceSkeleton({ theme }: { theme: WorkspaceTheme }) {
  return (
    <section
      className="space-y-2 rounded-lg border p-4"
      data-testid="evidence-section-loading"
      style={{
        backgroundColor: theme.surface,
        borderColor: theme.panelBorder,
        boxShadow: theme.shadowSoft,
      }}
      aria-label="Loading evidence"
    >
      <div
        className="h-3 w-32 animate-pulse rounded-full"
        style={{ backgroundColor: theme.surfaceMuted }}
      />
      <div className="grid grid-cols-2 gap-2">
        <div
          className="h-12 animate-pulse rounded-md"
          style={{ backgroundColor: theme.surfaceMuted }}
        />
        <div
          className="h-12 animate-pulse rounded-md"
          style={{ backgroundColor: theme.surfaceMuted }}
        />
      </div>
      <div
        className="h-3 w-full animate-pulse rounded-full"
        style={{ backgroundColor: theme.surfaceMuted }}
      />
      <div
        className="h-3 w-2/3 animate-pulse rounded-full"
        style={{ backgroundColor: theme.surfaceMuted }}
      />
    </section>
  );
}

function getErrorMessage(error: Error | string | null | undefined) {
  if (typeof error === "string") {
    return error;
  }

  return error?.message || "Unable to load evidence.";
}

function hasEvidenceData(evidence: NormalizedEvidence) {
  return (
    evidence.summaryCards.length > 0 ||
    evidence.sourceRows.length > 0 ||
    evidence.freshnessItems.length > 0 ||
    evidence.confidenceLabel !== "—" ||
    evidence.freshnessLabel !== "—"
  );
}

function getFreshnessWidth({
  valueHours,
  freshnessScore,
  maxHours,
}: {
  valueHours?: number;
  freshnessScore: number;
  maxHours: number;
}) {
  if (typeof valueHours === "number" && Number.isFinite(valueHours)) {
    return `${100 - (valueHours / maxHours) * 100}%`;
  }

  return `${Math.max(0, Math.min(100, freshnessScore))}%`;
}

function renderSourceRow({
  source,
  index,
  sources,
  theme,
}: {
  source: NormalizedEvidenceSourceRow;
  index: number;
  sources: NormalizedEvidenceSourceRow[];
  theme: WorkspaceTheme;
}) {
  return (
    <div key={source.id}>
      <div className="py-2">
        <p
          className="min-w-0 truncate text-[12px]"
          style={{ color: theme.textPrimary }}
        >
          {source.name}
        </p>
        <p className="text-[11px]" style={{ color: theme.textTertiary }}>
          {source.detail}
        </p>
      </div>
      {index < sources.length - 1 ? (
        <div className="h-px" style={{ backgroundColor: theme.panelBorder }} />
      ) : null}
    </div>
  );
}

export function EvidenceSection({
  section,
  theme,
}: {
  section: InspectorQuerySection<NormalizedEvidence>;
  theme: WorkspaceTheme;
}) {
  if (section.isLoading) {
    return <EvidenceSkeleton theme={theme} />;
  }

  if (section.error) {
    return (
      <EvidenceStateCard
        title="Evidence"
        message={getErrorMessage(section.error)}
        theme={theme}
        testId="evidence-section-error"
        tone="error"
        onRetry={section.onRetry}
      />
    );
  }

  if (!section.data || !hasEvidenceData(section.data)) {
    return (
      <EvidenceStateCard
        title="Evidence"
        message="No evidence sources, summaries, confidence, or freshness data yet"
        theme={theme}
        testId="evidence-section-empty"
      />
    );
  }

  const { summaryCards, sourceRows, confidenceLabel, freshnessLabel } =
    section.data;
  const freshnessItems = section.data.freshnessItems;
  const freshnessHours = freshnessItems
    .map((item) => item.valueHours)
    .filter(
      (value): value is number =>
        typeof value === "number" && Number.isFinite(value),
    );
  const maxHours = Math.max(...freshnessHours, 1);

  return (
    <section className="space-y-3 text-xs" data-testid="evidence-section">
      <article
        className="rounded-lg border p-4"
        style={{
          borderColor: theme.panelBorder,
          backgroundColor: theme.surface,
          boxShadow: theme.shadowSoft,
        }}
      >
        <div className="flex items-start justify-between gap-3">
          <h3
            className="text-[13px] font-semibold"
            style={{ color: theme.textPrimary }}
          >
            Provenance summary
          </h3>
          <div
            className="text-right text-[11px]"
            style={{ color: theme.textTertiary }}
          >
            <p>Confidence {confidenceLabel}</p>
            <p>Freshness {freshnessLabel}</p>
          </div>
        </div>
        {summaryCards.length ? (
          <div className="mt-2 grid grid-cols-2 gap-2">
            {summaryCards.map((item) => (
              <div
                key={item.id}
                className="rounded-md border p-2"
                style={{
                  borderColor: theme.panelBorder,
                  backgroundColor: theme.surfaceMuted,
                }}
              >
                <p
                  className="text-[11px]"
                  style={{ color: theme.textTertiary }}
                >
                  {item.label}
                </p>
                <p
                  className="text-[14px] font-semibold"
                  style={{ color: theme.textPrimary }}
                >
                  {item.value}
                </p>
              </div>
            ))}
          </div>
        ) : null}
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
          Sources used
        </h3>
        <div
          className="mt-2 h-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
        {sourceRows.length ? (
          sourceRows.map((source, index) =>
            renderSourceRow({ source, index, sources: sourceRows, theme }),
          )
        ) : (
          <p className="mt-2 text-[11px]" style={{ color: theme.textTertiary }}>
            No evidence sources recorded.
          </p>
        )}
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
          Freshness
        </h3>
        <p className="text-[11px]" style={{ color: theme.textTertiary }}>
          Server-provided freshness for each source
        </p>
        <div className="mt-2 space-y-2">
          {freshnessItems.length ? (
            freshnessItems.map((item) => (
              <div
                key={item.id}
                className="grid grid-cols-[1fr_70px] items-center gap-2"
              >
                <div className="min-w-0">
                  <p
                    className="text-[11px]"
                    style={{ color: theme.textSecondary }}
                  >
                    {item.label}
                  </p>
                  <div
                    className="mt-1 h-1 overflow-hidden rounded-full"
                    style={{ backgroundColor: theme.surfaceMuted }}
                  >
                    <div
                      className="h-full"
                      style={{
                        width: getFreshnessWidth({
                          valueHours: item.valueHours,
                          freshnessScore: item.freshnessScore,
                          maxHours,
                        }),
                        backgroundColor: theme.success,
                      }}
                    />
                  </div>
                </div>
                <span
                  className="text-right text-[11px]"
                  style={{ color: theme.textTertiary }}
                >
                  {item.valueLabel}
                </span>
              </div>
            ))
          ) : (
            <p className="text-[11px]" style={{ color: theme.textTertiary }}>
              No freshness data recorded.
            </p>
          )}
        </div>
      </article>
    </section>
  );
}
