import type { WorkspaceRunEvidenceResponse } from "@/controllers/API/queries/workspace";
import { normalizeEvidenceSection } from "./normalizeEvidenceSection";

const buildEvidenceResponse = (
  overrides: Partial<WorkspaceRunEvidenceResponse> = {},
): WorkspaceRunEvidenceResponse => ({
  summary: {},
  sources: [],
  evidenceSources: [],
  confidence: null,
  freshness: null,
  ...overrides,
});

describe("normalizeEvidenceSection", () => {
  it("prefers evidenceSources, safely maps rows, summaries, and numeric freshness bars", () => {
    const normalized = normalizeEvidenceSection(
      buildEvidenceResponse({
        sources: [
          {
            id: "legacy-source",
            name: "Legacy source",
            nameRedacted: false,
            sourceType: "table",
            confidence: 0.25,
            freshness: "older",
            metadata: { freshnessScore: 25 },
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
        evidenceSources: [
          {
            id: "source-1",
            name: "Sensitive warehouse table",
            nameRedacted: true,
            sourceType: "warehouse",
            confidence: null,
            freshness: null,
            metadata: { freshnessScore: 87, warehouse: "prod" },
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
        confidence: 0.91,
        freshness: null,
      }),
    );

    expect(normalized).toMatchObject({
      confidenceLabel: "91%",
      freshnessLabel: "—",
      sourceRows: [
        {
          id: "source-1",
          name: "Redacted source",
          sourceType: "unknown",
          typeLabel: "unknown",
          freshnessLabel: "—",
          confidenceLabel: "—",
          confidence: undefined,
          freshnessScore: 87,
        },
      ],
      freshnessItems: [
        {
          id: "source-1-freshness-0",
          label: "Redacted source",
          valueLabel: "—",
          freshnessScore: 87,
          displayMode: "bar",
        },
      ],
    });
    expect(normalized?.summaryCards).toEqual([
      { id: "evidence-sources", label: "Sources", value: "1" },
      { id: "evidence-confidence", label: "Confidence", value: "91%" },
      { id: "evidence-freshness", label: "Freshness", value: "—" },
      {
        id: "evidence-metadata",
        label: "Metadata",
        value: "freshnessScore: 1 · warehouse: 1",
      },
    ]);
  });

  it("falls back to sources and uses textual freshness rows when no numeric freshness score exists", () => {
    const normalized = normalizeEvidenceSection(
      buildEvidenceResponse({
        sources: [
          {
            id: "source-1",
            name: "Policy PDF",
            nameRedacted: false,
            sourceType: "document",
            confidence: 0.4,
            freshness: "Updated last week",
            metadata: { owner: "legal" },
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
        evidenceSources: [],
        confidence: null,
        freshness: "Mixed",
      }),
    );

    expect(normalized?.sourceRows).toMatchObject([
      {
        id: "source-1",
        name: "Policy PDF",
        sourceType: "document",
        confidenceLabel: "40%",
        freshnessLabel: "Updated last week",
      },
    ]);
    expect(normalized?.freshnessItems).toEqual([
      {
        id: "source-1-freshness-0",
        label: "Policy PDF",
        valueLabel: "Updated last week",
        freshnessScore: undefined,
        displayMode: "text",
      },
    ]);
  });

  it.each([
    { freshnessScore: 0.95, expected: 95 },
    { freshnessScore: 95, expected: 95 },
    { freshnessScore: 0.2, expected: 20 },
    { freshnessScore: "fresh", expected: undefined },
    { freshnessScore: Number.NaN, expected: undefined },
  ])(
    "normalizes freshness score $freshnessScore to $expected before rendering and warning checks",
    ({ freshnessScore, expected }) => {
      const normalized = normalizeEvidenceSection(
        buildEvidenceResponse({
          evidenceSources: [
            {
              id: "source-1",
              name: "Fresh source",
              nameRedacted: false,
              sourceType: "document",
              confidence: 0.9,
              freshness: "fresh",
              metadata: { freshnessScore },
              createdAt: "2026-06-08T12:00:00Z",
            },
          ],
          confidence: 0.9,
          freshness: "fresh",
        }),
      );

      expect(normalized?.sourceRows[0].freshnessScore).toBe(expected);
      expect(normalized?.freshnessItems[0].freshnessScore).toBe(expected);
      expect(normalized?.freshnessItems[0].displayMode).toBe(
        typeof expected === "number" ? "bar" : "text",
      );
    },
  );
  it.each([
    "knowledge_base",
    "file",
    "policy",
    "public_document",
    "web",
    "database",
  ])("preserves public backend evidence source type %s", (sourceType) => {
    const normalized = normalizeEvidenceSection(
      buildEvidenceResponse({
        evidenceSources: [
          {
            id: "source-1",
            name: "Public source",
            nameRedacted: false,
            sourceType,
            confidence: 0.9,
            freshness: "fresh",
            metadata: {},
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
      }),
    );

    expect(normalized?.sourceRows[0].sourceType).toBe(sourceType);
    expect(normalized?.sourceRows[0].typeLabel).toBe(sourceType);
  });
});
