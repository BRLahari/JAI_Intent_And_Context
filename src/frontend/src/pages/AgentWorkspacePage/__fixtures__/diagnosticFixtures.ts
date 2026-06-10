import type {
  NormalizedEvidenceSummaryCard,
  NormalizedTraceHandoffRow,
  NormalizedTraceTimelineItem,
  ToolChoice,
} from "../types";

export const TEST_TRACE_TIMELINE_ITEMS: NormalizedTraceTimelineItem[] = [
  {
    id: "api-only-timeline",
    tone: "blue",
    time: "15:14:00",
    title: "API-only trace timeline",
    detail: "Rendered from summary endpoint data",
  },
];

export const TEST_TRACE_HANDOFF_ITEMS: NormalizedTraceHandoffRow[] = [
  {
    id: "api-only-handoff",
    label: "API-only handoff",
    value: "complete",
  },
];

export const TEST_EVIDENCE_SUMMARY_METRICS: NormalizedEvidenceSummaryCard[] = [
  {
    id: "sources",
    label: "Sources",
    value: "4",
  },
  {
    id: "confidence",
    label: "Confidence",
    value: "95%",
    tone: "success",
  },
];

export const TEST_SNOWFLAKE_TOOL_CARD: ToolChoice = {
  id: "tool-snowflake-api",
  name: "snowflake.run_sql",
  reason: "Returned by persisted run detail API",
  score: 0.91,
  selected: true,
};
