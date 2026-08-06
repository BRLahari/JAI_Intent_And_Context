import type { WorkspaceTheme } from "../theme";
import type {
  AgentWorkspaceRun,
  InspectorQuerySection,
  NormalizedEvidence,
  NormalizedEvidenceSourceRow,
} from "../types";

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
  return evidence.sourceRows.length > 0;
}

function getFreshnessWidth(freshnessScore: number) {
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

// Both lists stay short enough that "Sources used" and "Freshness" are on screen together. A broad
// question can legitimately read fifteen or more tables, and two full-length lists stacked on each
// other push everything else off the panel.
//
// This is a bounded scroll area rather than a reveal-on-scroll observer. The observer approach does
// not work here: with only five short rows the trigger is already in view on first paint, so it
// fires immediately and expands the list before the reader has scrolled at all. A fixed height is
// also cheaper -- no effects, no state, and nothing that can reset mid-render and flicker.
//
// Nothing is hidden: the rows are reachable by scrolling the card, and the summary card above still
// reports the true total.
// pr-2 keeps the right-hand column clear of the scrollbar: without it the freshness value sits
// directly under the scrollbar track and reads as though it has been cut off.
const LIST_MAX_HEIGHT_CLASS = "max-h-[220px] overflow-y-auto pr-2";

function EvidenceSourceList({
  sources,
  theme,
}: {
  sources: NormalizedEvidenceSourceRow[];
  theme: WorkspaceTheme;
}) {
  const isScrollable = sources.length > 5;

  return (
    <div
      className={isScrollable ? LIST_MAX_HEIGHT_CLASS : undefined}
      data-testid={isScrollable ? "evidence-sources-scroll" : undefined}
    >
      {sources.map((source, index) =>
        renderSourceRow({ source, index, sources, theme }),
      )}
    </div>
  );
}

function EvidenceFreshnessList({
  items,
  theme,
}: {
  items: NormalizedEvidence["freshnessItems"];
  theme: WorkspaceTheme;
}) {
  const isScrollable = items.length > 5;

  // space-y-2 applies in both cases: this wrapper is now the rows' parent, so the card's own
  // spacing no longer reaches them.
  return (
    <div
      className={
        isScrollable ? `space-y-2 ${LIST_MAX_HEIGHT_CLASS}` : "space-y-2"
      }
      data-testid={isScrollable ? "evidence-freshness-scroll" : undefined}
    >
      {items.map((item) => (
        <div
          key={item.id}
          className="grid grid-cols-[1fr_70px] items-center gap-2"
        >
          <div className="min-w-0">
            <p className="text-[11px]" style={{ color: theme.textSecondary }}>
              {item.label}
            </p>
            {item.displayMode === "bar" &&
            typeof item.freshnessScore === "number" ? (
              <div
                className="mt-1 h-1 overflow-hidden rounded-full"
                style={{ backgroundColor: theme.surfaceMuted }}
              >
                <div
                  className="h-full"
                  style={{
                    width: getFreshnessWidth(item.freshnessScore),
                    backgroundColor: theme.success,
                  }}
                />
              </div>
            ) : (
              <p
                className="mt-1 truncate text-[11px]"
                style={{ color: theme.textTertiary }}
              >
                {item.valueLabel}
              </p>
            )}
          </div>
          <span
            className="text-right text-[11px]"
            style={{ color: theme.textTertiary }}
          >
            {item.valueLabel}
          </span>
        </div>
      ))}
    </div>
  );
}

export function EvidenceSection({
  section,
  theme,
  fallbackRun,
}: {
  section: InspectorQuerySection<NormalizedEvidence>;
  theme: WorkspaceTheme;
  fallbackRun?: AgentWorkspaceRun;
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
    const runStatus = fallbackRun?.status?.toLowerCase();
    if (runStatus === "failed") {
      return (
        <EvidenceStateCard
          title="Evidence"
          message="Evidence is unavailable because the run failed before producing an answer."
          theme={theme}
          testId="evidence-section-failed-empty"
        />
      );
    }
    return (
      <EvidenceStateCard
        title="Evidence"
        message="No company data was referenced for this answer."
        theme={theme}
        testId="evidence-section-empty"
      />
    );
  }

  const { summaryCards, sourceRows, confidenceLabel, freshnessLabel } =
    section.data;
  const freshnessItems = section.data.freshnessItems;
  const showPartialFailureWarning =
    fallbackRun?.status?.toLowerCase() === "failed";

  return (
    <section className="space-y-3 text-xs" data-testid="evidence-section">
      {showPartialFailureWarning ? (
        <div
          className="rounded-lg border px-3 py-2 text-[12px]"
          style={{
            borderColor: theme.warningBorder,
            color: theme.warning,
            backgroundColor: theme.surface,
          }}
          data-testid="evidence-section-partial-failure-warning"
        >
          Run failed after collecting partial observations.
        </div>
      ) : null}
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
            Where this answer came from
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
          Sources used for this answer
        </h3>
        <div
          className="mt-2 h-px"
          style={{ backgroundColor: theme.panelBorder }}
        />
        {sourceRows.length ? (
          <EvidenceSourceList sources={sourceRows} theme={theme} />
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
            <EvidenceFreshnessList items={freshnessItems} theme={theme} />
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
