import type { WorkspaceRunGuardrailsResponse } from "@/controllers/API/queries/workspace";
import type { AgentWorkspaceRun, NormalizedGuardrails } from "./types";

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

const asString = (value: unknown, fallback = "—") =>
  typeof value === "string" && value.trim() ? value : fallback;

const asNumber = (value: unknown, fallback = 0) =>
  typeof value === "number" && Number.isFinite(value) ? value : fallback;

const asSummaryStatus = (
  value: unknown,
): NormalizedGuardrails["summary"]["status"] => {
  if (value === "warning" || value === "failed") {
    return value;
  }
  return "pass";
};

const asCheckStatus = (
  value: unknown,
): NormalizedGuardrails["checks"][number]["status"] => {
  if (value === "warn" || value === "warning" || value === "failed") {
    return value;
  }
  return "pass";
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
  const checks = apiData.checks.map((check, index) => ({
    id: asString(check.id, `guardrail-check-${index}`),
    name: asString(check.name, "Guardrail check"),
    status: asCheckStatus(check.status),
    detail: asString(check.detail, "—"),
  }));
  const events = apiData.events.map((event, index) => ({
    id: asString(event.id, `guardrail-event-${index}`),
    timestamp: asString(event.createdAt ?? event.timestamp, "—"),
    status: asSummaryStatus(event.status),
    message: asString(event.message, "Guardrail event"),
    checkId: asString(event.checkId, "—"),
  }));

  return {
    summary: {
      passed: asNumber(summary.passed),
      total: asNumber(summary.total, checks.length),
      status: asSummaryStatus(summary.status),
    },
    checks,
    events,
  };
};
