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
        label: "Details",
        value: "1",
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
    "table",
    "query",
    "document",
    "knowledge_base",
    "api",
    "file",
    "policy",
    "public_document",
    "web",
    "database",
    "unknown",
  ])("preserves supported backend evidence source type %s", (sourceType) => {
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

  it("does not leak the original name for redacted sources", () => {
    const normalized = normalizeEvidenceSection(
      buildEvidenceResponse({
        evidenceSources: [
          {
            id: "source-1",
            name: "Secret finance table",
            nameRedacted: true,
            sourceType: "table",
            confidence: 0.8,
            freshness: "fresh",
            metadata: { originalName: "Secret finance table" },
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
      }),
    );

    expect(normalized?.sourceRows[0].name).toBe("Redacted source");
    expect(normalized?.sourceRows[0].detail).not.toContain(
      "Secret finance table",
    );
    expect(normalized?.freshnessItems[0].label).toBe("Redacted source");
  });

  it("returns empty source rows for an empty response", () => {
    const normalized = normalizeEvidenceSection(
      buildEvidenceResponse({
        confidence: 0.7,
        freshness: "fresh",
        summary: { generated: true },
      }),
    );

    expect(normalized?.sourceRows).toEqual([]);
    expect(normalized?.freshnessItems).toEqual([]);
    expect(normalized?.summaryCards).toHaveLength(4);
  });

  it("preserves backend source order and metadata sequence and rank", () => {
    const normalized = normalizeEvidenceSection(
      buildEvidenceResponse({
        evidenceSources: [
          {
            id: "source-2",
            name: "Second source",
            nameRedacted: false,
            sourceType: "document",
            confidence: 0.8,
            freshness: "fresh",
            metadata: { sequence: 2, rank: 20 },
            createdAt: "2026-06-08T12:00:00Z",
          },
          {
            id: "source-1",
            name: "First source",
            nameRedacted: false,
            sourceType: "table",
            confidence: 0.9,
            freshness: "fresh",
            metadata: { sequence: 1, rank: 10 },
            createdAt: "2026-06-08T12:00:00Z",
          },
        ],
      }),
    );

    expect(normalized?.sourceRows.map((row) => row.id)).toEqual([
      "source-2",
      "source-1",
    ]);
    expect(normalized?.sourceRows[0].metadata).toMatchObject({
      sequence: 2,
      rank: 20,
    });
    expect(normalized?.sourceRows[1].metadata).toMatchObject({
      sequence: 1,
      rank: 10,
    });
  });

  it("narrows to the latest answer only when a run holds evidence from more than one", () => {
    const build = (name: string, workspaceMessageId?: string) => ({
      id: `id-${name}`,
      runId: "run-1",
      name,
      nameRedacted: false,
      sourceType: "table",
      confidence: null,
      freshness: "now",
      metadata: workspaceMessageId ? { workspaceMessageId } : {},
      createdAt: "2026-08-05T06:44:00Z",
    });

    // Single answer: nothing is narrowed away.
    const singleAnswer = normalizeEvidenceSection({
      summary: {},
      confidence: null,
      freshness: null,
      sources: [],
      evidenceSources: [build("orders", "msg-1"), build("items", "msg-1")],
    } as never);
    expect(singleAnswer?.sourceRows.map((row) => row.name)).toEqual([
      "Orders",
      "Items",
    ]);

    // Two answers: only the latest answer's sources remain, plus any that cannot be attributed.
    const twoAnswers = normalizeEvidenceSection({
      summary: {},
      confidence: null,
      freshness: null,
      sources: [],
      evidenceSources: [
        build("old_table", "msg-1"),
        build("unattributed"),
        build("new_table", "msg-2"),
      ],
    } as never);
    expect(twoAnswers?.sourceRows.map((row) => row.name)).toEqual([
      "Unattributed",
      "New table",
    ]);
  });

  it("collapses repeat reads of the same source but never merges redacted ones", () => {
    const build = (
      name: string,
      freshness: string,
      nameRedacted = false,
    ) => ({
      id: `id-${name}-${freshness}`,
      runId: "run-1",
      name,
      nameRedacted,
      sourceType: "table",
      confidence: null,
      freshness,
      metadata: {},
      createdAt: "2026-08-05T06:44:00Z",
    });

    // Three statements each reading the same two tables: six rows, two real sources.
    const normalized = normalizeEvidenceSection({
      summary: {},
      confidence: null,
      freshness: null,
      sources: [],
      evidenceSources: [
        build("information_schema.tables", "2h"),
        build("information_schema.columns", "2h"),
        build("information_schema.tables", "1h"),
        build("information_schema.columns", "1h"),
        build("INFORMATION_SCHEMA.TABLES", "now"),
      ],
    } as never);

    expect(normalized?.sourceRows.map((row) => row.name)).toEqual([
      "Tables",
      "Columns",
    ]);
    // The earliest read wins, so freshness is never flattered by a later one.
    expect(normalized?.sourceRows[0].freshnessLabel).toBe("2h");
    expect(
      normalized?.summaryCards.find((card) => card.id === "evidence-sources")
        ?.value,
    ).toBe("2");

    // Redacted sources are indistinguishable by name, so they must not be merged.
    const redacted = normalizeEvidenceSection({
      summary: {},
      confidence: null,
      freshness: null,
      sources: [],
      evidenceSources: [
        build("[REDACTED]", "1h", true),
        build("[REDACTED]", "1h", true),
      ],
    } as never);
    expect(redacted?.sourceRows).toHaveLength(2);
  });

  it("leaves document and file names exactly as recorded", () => {
    // The schema-stripping step is for warehouse object names only. Applied to a filename it splits
    // on the extension separator and keeps the wrong half, so the SharePoint document
    // "Testing Sharepoint.docx" was titled "Docx" -- the one part carrying no information.
    const build = (name: string, sourceType: string) => ({
      id: `id-${sourceType}`,
      runId: "run-1",
      name,
      nameRedacted: false,
      sourceType,
      confidence: null,
      freshness: "now",
      metadata: { toolName: "sharepoint.search_documents" },
      createdAt: "2026-08-07T10:42:53Z",
    });

    const normalized = normalizeEvidenceSection({
      summary: {},
      confidence: null,
      freshness: null,
      sources: [],
      evidenceSources: [
        build("Testing Sharepoint.docx", "document"),
        build("Q3 forecast.xlsx", "file"),
        build("sharepoint.list_sites", "api"),
      ],
    } as never);

    expect(normalized?.sourceRows.map((row) => row.name)).toEqual([
      "Testing Sharepoint.docx",
      "Q3 forecast.xlsx",
      "sharepoint.list_sites",
    ]);

    // The title is already the exact name, so the detail line must not repeat it.
    expect(normalized?.sourceRows[0].detail).toBe("document · fresh now");
  });

  it("renders qualified table names so a reader can tell the rows apart", () => {
    const build = (name: string) => ({
      id: `id-${name}`,
      runId: "run-1",
      name,
      nameRedacted: false,
      sourceType: "table",
      confidence: null,
      freshness: "1m",
      metadata: { queryHash: "44473f6212345678" },
      createdAt: "2026-08-05T07:00:00Z",
    });

    const normalized = normalizeEvidenceSection({
      summary: {},
      confidence: null,
      freshness: null,
      sources: [],
      evidenceSources: [
        build("information_schema.tables"),
        build(
          "amazon_inventory_planning_analytics.load_amazon_vat_transactions_jan_2025",
        ),
        build(
          "amazon_inventory_planning_analytics.load_amazon_vat_transactions_mar_2025",
        ),
        build("amazon_inventory_planning_analytics.stg_amazon_vat_transactions"),
        build("amazon_inventory_planning_analytics.fact_daily_demand"),
        build("amazon_inventory_planning_analytics.vw_reorder_candidates"),
      ],
    } as never);

    // The months are what differ, so the months must survive.
    expect(normalized?.sourceRows.map((row) => row.name)).toEqual([
      "Tables",
      "Amazon vat transactions jan 2025",
      "Amazon vat transactions mar 2025",
      "Amazon vat transactions",
      "Daily demand",
      "Reorder candidates",
    ]);

    // The schema is not lost, it moves to the detail line.
    expect(normalized?.sourceRows[1].detail).toBe(
      "amazon_inventory_planning_analytics.load_amazon_vat_transactions_jan_2025 · table · fresh 1m · ref 44473f62",
    );
    expect(normalized?.sourceRows[0].detail).toBe(
      "information_schema.tables · table · fresh 1m · ref 44473f62",
    );

    // The freshness panel reuses the same readable names.
    expect(normalized?.freshnessItems.map((item) => item.label)).toEqual([
      "Tables",
      "Amazon vat transactions jan 2025",
      "Amazon vat transactions mar 2025",
      "Amazon vat transactions",
      "Daily demand",
      "Reorder candidates",
    ]);
  });
});
