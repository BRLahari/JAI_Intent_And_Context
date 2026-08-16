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

// Layer prefixes used by warehouse naming conventions. They describe how a table is built, which
// the reader does not need, and they push the distinguishing part of the name out of view.
const SOURCE_NAME_PREFIXES = [
  "vw_",
  "load_",
  "stg_",
  "fact_",
  "dim_",
  "bridge_",
];

/**
 * Turns a qualified database object name into something a non-technical reader can tell apart.
 *
 * `amazon_inventory_planning_analytics.load_amazon_vat_transactions_jan_2025` becomes
 * `Amazon vat transactions jan 2025`. The schema moves out of the title because every source in a
 * run usually shares it, so repeating 35 identical characters on each row truncated the only part
 * that differed -- eleven monthly tables all rendered as `...load_amazon_vat_t...`.
 *
 * This is a reformat, never a rename: no lookup table to fall out of date, and no way to mislabel a
 * source. The schema is not discarded, it moves to the detail line beneath.
 */
const toReadableSourceName = (rawName: string) => {
  const objectName = rawName.split(".").pop() ?? rawName;
  const prefix = SOURCE_NAME_PREFIXES.find((candidate) =>
    objectName.toLowerCase().startsWith(candidate),
  );
  const withoutPrefix = prefix ? objectName.slice(prefix.length) : objectName;
  const words = withoutPrefix.replace(/_/g, " ").trim();

  if (!words) {
    return rawName;
  }

  return `${words.charAt(0).toUpperCase()}${words.slice(1)}`;
};

// Only warehouse object names are reformatted. A document, file or API name is already what the
// reader would call it, and the schema-stripping step would mangle it: splitting "Testing
// Sharepoint.docx" on "." and keeping the last segment titled the SharePoint source "Docx".
const REFORMATTED_SOURCE_TYPES = new Set<EvidenceSourceType>([
  "table",
  "query",
  "database",
  "knowledge_base",
]);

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

const getSourceMessageId = (source: EvidenceSource) =>
  asOptionalString(asRecord(source.metadata).workspaceMessageId);

/**
 * Collapses repeat reads of the same source into one row.
 *
 * One answer can query the same table several times -- an agent answering a broad question may run
 * three statements that each read the same two tables, producing six rows for two actual sources.
 * The user's question is "which sources did this answer use", so the honest answer is the distinct
 * set. Every read stays recorded server-side; only the display is collapsed.
 *
 * Keeps the earliest occurrence, so the freshness shown is the oldest read rather than flattering
 * the answer with the most recent one. Redacted sources are never merged, since their names are
 * deliberately indistinguishable and collapsing them would understate how many were used.
 */
const collapseRepeatedSources = (sources: EvidenceSource[]) => {
  const seen = new Set<string>();

  return sources.filter((source) => {
    if (source.nameRedacted) {
      return true;
    }

    const key = `${source.sourceType ?? ""}:${(source.name ?? "").toLowerCase()}`;

    if (seen.has(key)) {
      return false;
    }

    seen.add(key);
    return true;
  });
};

/**
 * Narrows evidence to the most recent answer in the run.
 *
 * The endpoint returns every source recorded for the whole run, so a long conversation accumulates
 * them and a user reading one answer cannot tell which lookups produced it. Sources arrive in
 * chronological order, so the last one identifies the latest answer.
 *
 * Deliberately conservative: it only narrows when the run genuinely holds more than one answer's
 * worth of evidence, so single-answer runs render exactly as before. Sources with no message id are
 * always kept -- they cannot be attributed to another answer, so hiding them would lose real data.
 */
const scopeToLatestAnswer = (sources: EvidenceSource[]) => {
  const messageIds = sources.map(getSourceMessageId).filter(Boolean);
  const distinctIds = new Set(messageIds);

  if (distinctIds.size < 2) {
    return sources;
  }

  const latestMessageId = messageIds[messageIds.length - 1];

  return sources.filter((source) => {
    const messageId = getSourceMessageId(source);
    return !messageId || messageId === latestMessageId;
  });
};

const getAvailableMetadataCount = (sources: EvidenceSource[]) =>
  sources.filter((source) => Object.keys(asRecord(source.metadata)).length > 0)
    .length;

// The card previously listed a tally of raw metadata keys, e.g.
// "database: 1 · queryHash: 1 · sourceFlowId: 1 · workspaceMessageId: 1". Those are backend
// field names — several of them internal correlation ids — so the card read as noise to anyone
// who did not already know the data model. The honest, useful number is how many of the sources
// carry any supporting detail at all.
const buildMetadataSummaryLabel = (sources: EvidenceSource[]) =>
  String(getAvailableMetadataCount(sources));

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
  const rawName = asString(source.name, "");
  const displayName = source.nameRedacted
    ? "Redacted source"
    : !rawName
      ? "Evidence source"
      : REFORMATTED_SOURCE_TYPES.has(sourceType)
        ? toReadableSourceName(rawName)
        : rawName;
  // The fully qualified name, shown only when the readable title differs from it. Someone checking
  // a figure needs the exact object to hand to their data team, and "Reorder candidates" is not
  // something they can look up. Repeating it when the reformat changed nothing would just be noise.
  const exactName =
    source.nameRedacted || !rawName || rawName === displayName
      ? undefined
      : rawName;

  const queryHash = asOptionalString(metadata.queryHash ?? metadata.query_hash);
  // Only state what is actually known. A trailing "conf —" reads as something broken rather than
  // something absent, and the full 64-character hash is a support identifier, not content: the
  // first 8 characters locate the row, and the untruncated value stays in `metadata` for anyone
  // who needs it.
  const detailParts = [
    ...(exactName ? [exactName] : []),
    sourceType,
    ...(freshnessLabel !== EMPTY_LABEL ? [`fresh ${freshnessLabel}`] : []),
    ...(confidenceLabel !== EMPTY_LABEL ? [`conf ${confidenceLabel}`] : []),
    ...(queryHash ? [`ref ${queryHash.slice(0, 8)}`] : []),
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

  const sources = collapseRepeatedSources(
    scopeToLatestAnswer(getEvidenceSources(response)),
  );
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
        label: "Details",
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
