import type { WorkspaceRunGuardrailsResponse } from "@/controllers/API/queries/workspace";
import type {
  AgentWorkspaceRun,
  NormalizedGuardrails,
} from "../contracts/agentWorkspaceRun";

type GuardrailsFallbackRun = Pick<
  AgentWorkspaceRun,
  "guardrails" | "guardrailChecks" | "guardrailEvents"
>;

type NormalizeGuardrailsSectionParams = {
  apiData?: WorkspaceRunGuardrailsResponse | null;
  fallbackRun?: GuardrailsFallbackRun | null;
};

const asRecord = (value: unknown): Record<string, unknown> =>
  typeof value === "object" && value !== null
    ? (value as Record<string, unknown>)
    : {};

const asOptionalRecord = (
  value: unknown,
): Record<string, unknown> | undefined => {
  const record = asRecord(value);
  return Object.keys(record).length > 0 ? record : undefined;
};

const asString = (value: unknown, fallback = "—") =>
  typeof value === "string" && value.trim() ? value : fallback;

const isValidSummaryNumber = (value: unknown): value is number =>
  typeof value === "number" && Number.isFinite(value) && value >= 0;

const isValidSummaryStatus = (
  value: unknown,
): value is NormalizedGuardrails["summary"]["status"] =>
  value === "pass" || value === "warning" || value === "failed";

const asCheckStatus = (
  value: unknown,
): NormalizedGuardrails["checks"][number]["status"] => {
  if (value === "warn" || value === "warning" || value === "failed") {
    return value;
  }
  return "pass";
};

const asEventStatus = (
  value: unknown,
): NormalizedGuardrails["events"][number]["status"] => {
  if (value === "failed") {
    return "failed";
  }

  if (value === "warn" || value === "warning") {
    return "warning";
  }

  return "pass";
};

const deriveGuardrailsSummary = (
  checks: NormalizedGuardrails["checks"],
  events: NormalizedGuardrails["events"],
): NormalizedGuardrails["summary"] => {
  const hasFailure =
    events.some((event) => event.status === "failed") ||
    checks.some((check) => check.status === "failed");
  const hasWarning =
    checks.some(
      (check) => check.status === "warn" || check.status === "warning",
    ) || events.some((event) => event.status === "warning");

  return {
    passed: checks.filter((check) => check.status === "pass").length,
    total: checks.length,
    status: hasFailure ? "failed" : hasWarning ? "warning" : "pass",
  };
};

/**
 * Normalizes API guardrail payloads into the exact shape consumed by
 * AgentWorkspacePage inspector sections, with explicit run-model fallback for
 * local shells and sessions that do not have persisted guardrail API data yet.
 */
export const normalizeGuardrailsSection = ({
  apiData,
  fallbackRun,
}: NormalizeGuardrailsSectionParams): NormalizedGuardrails => {
  if (!apiData) {
    return {
      summary: fallbackRun?.guardrails ?? {
        passed: 0,
        total: 0,
        status: "pass",
      },
      checks: fallbackRun?.guardrailChecks ?? [],
      events: fallbackRun?.guardrailEvents ?? [],
    };
  }

  const summary = asRecord(apiData.summary);
  const checks = apiData.checks.map((check, index) => {
    const metadata = asOptionalRecord(check.metadata);

    return {
      id: asString(check.id, `guardrail-check-${index}`),
      name: asString(check.name, "Guardrail check"),
      status: asCheckStatus(check.status),
      detail: asString(check.detail, "—"),
      ...(metadata ? { metadata } : {}),
    };
  });
  const checkMetadataById = new Map(
    checks
      .filter((check) => check.metadata)
      .map((check) => [check.id, check.metadata] as const),
  );
  const events = apiData.events.map((event, index) => {
    const checkId = asString(event.checkId, "—");
    const metadata =
      asOptionalRecord(event.metadata) ?? checkMetadataById.get(checkId);

    return {
      id: asString(event.id, `guardrail-event-${index}`),
      timestamp: asString(event.createdAt ?? event.timestamp, "—"),
      status: asEventStatus(event.status),
      message: asString(event.message, "Guardrail event"),
      checkId,
      ...(metadata ? { metadata } : {}),
    };
  });

  const derivedSummary = deriveGuardrailsSummary(checks, events);

  return {
    summary: {
      passed: isValidSummaryNumber(summary.passed)
        ? summary.passed
        : derivedSummary.passed,
      total: isValidSummaryNumber(summary.total)
        ? summary.total
        : derivedSummary.total,
      status: isValidSummaryStatus(summary.status)
        ? summary.status
        : derivedSummary.status,
    },
    checks,
    events,
  };
};
