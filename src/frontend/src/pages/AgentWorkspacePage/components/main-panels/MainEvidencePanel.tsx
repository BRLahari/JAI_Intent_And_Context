import type { WorkspaceEvidenceSourceItem } from "@/controllers/API/queries/workspace";
import type { WorkspaceTheme } from "../../theme";
import type { AgentWorkspaceRun, EvidenceSource } from "../../types";
import {
  FieldList,
  isPresent,
  KeyValueGrid,
  MainPanelState,
  PanelCard,
} from "./shared";

export type MainEvidencePanelData = {
  summary?: string;
  sources?: Array<WorkspaceEvidenceSourceItem | EvidenceSource>;
  evidenceSources?: Array<WorkspaceEvidenceSourceItem | EvidenceSource>;
  confidence?: number | string;
  freshness?: string;
  evidence?: AgentWorkspaceRun["evidence"];
};

type MainEvidencePanelProps = MainEvidencePanelData & {
  run?: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainEvidencePanelData;
  isLoading?: boolean;
  error?: Error | string | null;
  onRetry?: () => void;
};

function formatConfidence(confidence?: number | string | null) {
  if (typeof confidence === "number") {
    return `${Math.round(confidence * 100)}%`;
  }

  return confidence ?? "—";
}

export function MainEvidencePanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
  summary,
  sources,
  evidenceSources,
  confidence,
  freshness,
  evidence,
}: MainEvidencePanelProps) {
  const resolvedEvidence = data?.evidence ?? evidence ?? run?.evidence;
  const resolvedSummary = data?.summary ?? summary;
  const resolvedSources =
    data?.sources ??
    data?.evidenceSources ??
    sources ??
    evidenceSources ??
    run?.evidenceSources ??
    [];
  const resolvedConfidence = data?.confidence ?? confidence;
  const resolvedFreshness =
    data?.freshness ?? freshness ?? resolvedEvidence?.freshness;
  const hasData =
    isPresent(resolvedSummary) ||
    resolvedSources.length > 0 ||
    isPresent(resolvedConfidence) ||
    isPresent(resolvedFreshness) ||
    !!resolvedEvidence;

  return (
    <MainPanelState
      title="Evidence"
      loadingLabel="Loading evidence sources..."
      emptyLabel="Evidence summaries, sources, confidence, and freshness will appear here when available."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
      testId="main-evidence-panel"
    >
      <div className="space-y-3">
        <PanelCard
          title="Provenance summary"
          theme={theme}
          testId="main-evidence-panel-summary"
        >
          {resolvedSummary ? (
            <p style={{ color: theme.textSecondary }}>{resolvedSummary}</p>
          ) : resolvedEvidence ? (
            <FieldList
              items={[
                { label: "Warehouse", value: resolvedEvidence.warehouse },
                { label: "Source", value: resolvedEvidence.source },
                { label: "Rows scanned", value: resolvedEvidence.rowsScanned },
                { label: "Query hash", value: resolvedEvidence.queryHash },
              ]}
              theme={theme}
            />
          ) : (
            <p style={{ color: theme.textTertiary }}>No summary provided.</p>
          )}
        </PanelCard>

        <PanelCard
          title="Quality"
          theme={theme}
          testId="main-evidence-panel-quality"
        >
          <KeyValueGrid
            items={[
              {
                label: "Confidence",
                value: formatConfidence(resolvedConfidence),
              },
              { label: "Freshness", value: resolvedFreshness ?? "—" },
            ]}
            theme={theme}
          />
        </PanelCard>

        <PanelCard
          title="Sources"
          theme={theme}
          testId="main-evidence-panel-sources"
        >
          {resolvedSources.length ? (
            <div className="space-y-2">
              {resolvedSources.map((source) => (
                <div
                  key={source.id}
                  className="rounded-md border p-3"
                  style={{
                    backgroundColor: theme.surfaceMuted,
                    borderColor: theme.panelBorder,
                  }}
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p
                        className="truncate font-medium"
                        style={{ color: theme.textPrimary }}
                      >
                        {source.name ?? "Redacted source"}
                      </p>
                      <p className="mt-1" style={{ color: theme.textTertiary }}>
                        {"sourceType" in source
                          ? source.sourceType
                          : source.type}{" "}
                        · fresh {source.freshness ?? "—"}
                      </p>
                    </div>
                    <span
                      className="font-mono"
                      style={{ color: theme.textSecondary }}
                    >
                      {formatConfidence(source.confidence)}
                    </span>
                  </div>
                </div>
              ))}
            </div>
          ) : (
            <p style={{ color: theme.textTertiary }}>
              No evidence sources recorded.
            </p>
          )}
        </PanelCard>
      </div>
    </MainPanelState>
  );
}
