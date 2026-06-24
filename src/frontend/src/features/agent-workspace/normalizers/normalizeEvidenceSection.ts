import type { WorkspaceRunEvidenceResponse } from "@/controllers/API/queries/workspace";
import type { NormalizedEvidence } from "../contracts/agentWorkspaceRun";

type EvidenceSource = WorkspaceRunEvidenceResponse["evidenceSources"][number];
type EvidenceSourceType = NonNullable<
  NormalizedEvidence["sourceRows"][number]["sourceType"]
>;

const EMPTY_LABEL = "—";

const asRecord = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {};

const asString = (value: unknown, fallback = EMPTY_LABEL) =>
  typeof value === "string" && value.trim() ? value : fallback;

const asOptionalString = (value: unknown) =>
  typeof value === "string" && value.trim() ? value : undefined;

const asNumericScore = (value: unknown) =>
  typeof value === "number" && Number.isFinite(value) ? value : undefined;

export const normalizeFreshnessScore = (value: unknown): number | undefined => {
  if (typeof value !== "number" || !Number.isFinite(value)) {
    return undefined;
  }

  return value <= 1 ? value * 100 : value;
};

const formatEvidenceConfidence = (confidence?: number | null) =>
  typeof confidence === "number" && Number.isFinite(confidence)
    ? `${Math.round(confidence * 100)}%`
    : EMPTY_LABEL;

const mapEvidenceSourceType = (value: unknown): EvidenceSourceType => {
  if (
    value === "table" ||
    value === "query" ||
    value === "document" ||
    value === "knowledge_base" ||
    value === "file" ||
    value === "api" ||
    value === "policy" ||
    value === "public_document" ||
    value === "web" ||
    value === "database"
  ) {
    return value;
  }

  return "unknown";
};

const getEvidenceSources = (response: WorkspaceRunEvidenceResponse) =>
  response.evidenceSources.length > 0
    ? response.evidenceSources
    : response.sources;

const getAvailableMetadataCount = (sources: EvidenceSource[]) =>
  sources.filter((source) => Object.keys(asRecord(source.metadata)).length > 0)
    .length;

const getMetadataGroupCounts = (sources: EvidenceSource[]) => {
  const groupCounts = new Map<string, number>();

  sources.forEach((source) => {
    Object.keys(asRecord(source.metadata)).forEach((key) => {
      groupCounts.set(key, (groupCounts.get(key) ?? 0) + 1);
    });
  });

  return Array.from(groupCounts.entries())
    .sort(([leftKey], [rightKey]) => leftKey.localeCompare(rightKey))
    .map(([key, count]) => `${key}: ${count}`)
    .join(" · ");
};

const buildMetadataSummaryLabel = (sources: EvidenceSource[]) => {
  const groupedCounts = getMetadataGroupCounts(sources);

  if (groupedCounts) {
    return groupedCounts;
  }

  return String(getAvailableMetadataCount(sources));
};

const mapSourceToRow = (
  source: EvidenceSource,
  index: number,
): NormalizedEvidence["sourceRows"][number] => {
  const metadata = asRecord(source.metadata);
  const sourceType = mapEvidenceSourceType(source.sourceType);
  const freshnessLabel = asString(source.freshness, EMPTY_LABEL);
  const freshnessStatus = asOptionalString(
    metadata.freshnessStatus ?? metadata.freshness_status,
  );
  const confidenceLabel = formatEvidenceConfidence(source.confidence);
  // Original names for redacted sources must not be surfaced in UI strings.
  const displayName = source.nameRedacted
    ? "Redacted source"
    : asString(source.name, "Evidence source");

  const queryHash = asOptionalString(metadata.queryHash ?? metadata.query_hash);
  const detailParts = [
    sourceType,
    `fresh ${freshnessLabel}`,
    `conf ${confidenceLabel}`,
    ...(queryHash ? [`queryHash ${queryHash}`] : []),
  ];

  return {
    id: asString(source.id, `evidence-source-${index}`),
    name: displayName,
    nameRedacted: source.nameRedacted,
    sourceType,
    typeLabel: sourceType,
    freshnessLabel,
    freshnessStatus,
    confidenceLabel,
    detail: detailParts.join(" · "),
    confidence: asNumericScore(source.confidence),
    freshnessScore: normalizeFreshnessScore(metadata.freshnessScore),
    metadata,
  };
};

/**
 * Normalizes the workspace run /evidence response into the exact display model
 * consumed by the Agent Workspace evidence inspector.
 */
export const normalizeEvidenceSection = (
  response?: WorkspaceRunEvidenceResponse | null,
): NormalizedEvidence | undefined => {
  if (!response) {
    return undefined;
  }

  const sources = getEvidenceSources(response);
  const sourceRows = sources.map(mapSourceToRow);
  const topLevelFreshness = asString(response.freshness, EMPTY_LABEL);
  const summary = asRecord(response.summary);
  const topLevelFreshnessStatus = asOptionalString(
    summary.freshnessStatus ?? summary.freshness_status,
  );
  const topLevelConfidence = asNumericScore(response.confidence);

  return {
    summaryCards: [
      {
        id: "evidence-sources",
        label: "Sources",
        value: String(sources.length),
      },
      {
        id: "evidence-confidence",
        label: "Confidence",
        value: formatEvidenceConfidence(response.confidence),
      },
      {
        id: "evidence-freshness",
        label: "Freshness",
        value: topLevelFreshness,
      },
      {
        id: "evidence-metadata",
        label: "Metadata",
        value: buildMetadataSummaryLabel(sources),
      },
    ],
    sourceRows,
    confidenceLabel: formatEvidenceConfidence(response.confidence),
    confidence: topLevelConfidence,
    freshnessLabel: topLevelFreshness,
    freshnessStatus: topLevelFreshnessStatus,
    freshnessItems: sourceRows.map((source, index) => ({
      id: `${source.id}-freshness-${index}`,
      label: source.name,
      valueLabel: source.freshnessLabel,
      freshnessScore: source.freshnessScore,
      freshnessStatus: source.freshnessStatus,
      displayMode: typeof source.freshnessScore === "number" ? "bar" : "text",
    })),
  };
};
