/** Data-only presentation contract. No HTML, code, URLs or arbitrary CSS. */
export type InsightTone = "neutral" | "positive" | "negative" | "warning";
export type PresentationDataset = {
  id: string;
  title: string;
  columns: string[];
  rows: Record<string, string | number | null>[];
  truncated: boolean;
};
export type PresentationChart = {
  type: "bar" | "line" | "stacked_bar";
  title: string;
  dataset: string;
  x: string;
  series: { key: string; label: string }[];
  unit?: string;
};
export type DataPresentation = {
  type: "data_visualization";
  version: 1;
  datasets: PresentationDataset[];
  charts: PresentationChart[];
  kpis: {
    label: string;
    dataset: string;
    row: number;
    column: string;
    tone: InsightTone;
  }[];
  insights: { text: string; tone: InsightTone }[];
};

const record = (value: unknown): Record<string, unknown> | undefined =>
  value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : undefined;
const label = (value: unknown, max = 180): value is string =>
  typeof value === "string" && value.trim().length > 0 && value.length <= max;
const tones = new Set(["neutral", "positive", "negative", "warning"]);
export const numericValue = (value: unknown): number | undefined => {
  if (typeof value !== "number" && typeof value !== "string") return undefined;
  if (
    typeof value === "string" &&
    !/^[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:e[+-]?\d+)?$/i.test(value.trim())
  )
    return undefined;
  const result = Number(value);
  return Number.isFinite(result) && Math.abs(result) <= 1e15
    ? result
    : undefined;
};

export function parseDataPresentation(
  value: unknown,
): DataPresentation | undefined {
  const data = record(value);
  if (
    !data ||
    data.type !== "data_visualization" ||
    data.version !== 1 ||
    !Array.isArray(data.datasets) ||
    data.datasets.length === 0 ||
    data.datasets.length > 4 ||
    !Array.isArray(data.charts) ||
    data.charts.length > 4 ||
    !Array.isArray(data.kpis) ||
    data.kpis.length > 6 ||
    !Array.isArray(data.insights) ||
    data.insights.length > 6
  )
    return undefined;
  const datasets: PresentationDataset[] = [];
  for (const raw of data.datasets) {
    const d = record(raw);
    if (
      !d ||
      !label(d.id, 80) ||
      !label(d.title) ||
      datasets.some((x) => x.id === d.id) ||
      !Array.isArray(d.columns) ||
      !d.columns.length ||
      d.columns.length > 20 ||
      !d.columns.every(
        (x) =>
          label(x, 80) &&
          !["__proto__", "prototype", "constructor"].includes(x),
      ) ||
      new Set(d.columns).size !== d.columns.length ||
      !Array.isArray(d.rows) ||
      !d.rows.length ||
      d.rows.length > 200 ||
      typeof d.truncated !== "boolean"
    )
      return undefined;
    const columns = d.columns as string[];
    const rows: PresentationDataset["rows"] = [];
    for (const rawRow of d.rows) {
      const row = record(rawRow);
      if (
        !row ||
        columns.some((key) => !Object.hasOwn(row, key)) ||
        Object.keys(row).some((key) => !columns.includes(key))
      )
        return undefined;
      const values: Record<string, string | number | null> = {};
      for (const key of columns) {
        const cell = row[key];
        if (
          cell !== null &&
          !(typeof cell === "string" && cell.length <= 500) &&
          !(typeof cell === "number" && Number.isFinite(cell))
        )
          return undefined;
        values[key] = cell as string | number | null;
      }
      rows.push(values);
    }
    datasets.push({
      id: d.id,
      title: d.title,
      columns,
      rows,
      truncated: d.truncated,
    });
  }
  const charts: PresentationChart[] = [];
  for (const raw of data.charts) {
    const c = record(raw);
    const dataset = datasets.find((d) => d.id === c?.dataset);
    // Accept the common single-series shorthand without relaxing column/value validation.
    const rawSeriesList =
      c?.series === undefined && typeof c?.y === "string"
        ? [{ key: c.y, label: c.y }]
        : c?.series;
    if (
      !c ||
      !dataset ||
      !["bar", "line", "stacked_bar"].includes(String(c.type)) ||
      !label(c.title) ||
      typeof c.x !== "string" ||
      !dataset.columns.includes(c.x) ||
      dataset.rows.some((row) => row[c.x as string] === null) ||
      !Array.isArray(rawSeriesList) ||
      !rawSeriesList.length ||
      rawSeriesList.length > 4 ||
      (c.unit !== undefined && !label(c.unit, 30))
    )
      return undefined;
    const series: PresentationChart["series"] = [];
    for (const rawSeries of rawSeriesList) {
      const s = record(rawSeries);
      if (
        !s ||
        !label(s.key, 80) ||
        s.key === c.x ||
        !label(s.label, 80) ||
        !dataset.columns.includes(s.key) ||
        series.some((x) => x.key === s.key) ||
        dataset.rows.some(
          (row) =>
            row[s.key as string] !== null &&
            numericValue(row[s.key as string]) === undefined,
        ) ||
        !dataset.rows.some(
          (row) => numericValue(row[s.key as string]) !== undefined,
        )
      )
        return undefined;
      series.push({ key: s.key, label: s.label });
    }
    // Stacking must not conceal missing values. Use a grouped chart for incomplete series.
    if (
      c.type === "stacked_bar" &&
      dataset.rows.some((row) => series.some((s) => row[s.key] === null))
    )
      return undefined;
    charts.push({
      type: c.type as PresentationChart["type"],
      title: c.title,
      dataset: dataset.id,
      x: c.x,
      series,
      ...(c.unit ? { unit: c.unit as string } : {}),
    });
  }
  const kpis: DataPresentation["kpis"] = [];
  for (const raw of data.kpis) {
    const k = record(raw);
    const dataset = datasets.find((d) => d.id === k?.dataset);
    const kpiLabel = k?.label ?? k?.title;
    const tone = k?.tone ?? "neutral";
    if (
      !k ||
      !dataset ||
      !label(kpiLabel) ||
      !Number.isInteger(k.row) ||
      Number(k.row) < 0 ||
      Number(k.row) >= dataset.rows.length ||
      typeof k.column !== "string" ||
      !dataset.columns.includes(k.column) ||
      !tones.has(String(tone))
    )
      return undefined;
    // Summary cards must use a dedicated one-row dataset. Never display the
    // first daily/category row as an overall total supplied by a model.
    if (dataset.rows.length !== 1) continue;
    kpis.push({
      label: kpiLabel,
      dataset: dataset.id,
      row: Number(k.row),
      column: k.column,
      tone: tone as InsightTone,
    });
  }
  const insights: DataPresentation["insights"] = [];
  for (const raw of data.insights) {
    const i = record(raw);
    if (!i || !label(i.text, 600) || !tones.has(String(i.tone)))
      return undefined;
    insights.push({ text: i.text, tone: i.tone as InsightTone });
  }
  if (!charts.length && !kpis.length && !insights.length) return undefined;
  return {
    type: "data_visualization",
    version: 1,
    datasets,
    charts,
    kpis,
    insights,
  };
}

/** Only remove complete, valid fences. Invalid/streaming JSON remains readable. */
export function extractDataPresentations(text: string) {
  const presentations: DataPresentation[] = [];
  if (text.length > 300_000) return { text, presentations };
  const prose = text.replace(
    /```jai-visualization[^\S\n]*\r?\n([\s\S]*?)\r?\n```/g,
    (fence, json: string) => {
      if (json.length > 100_000 || presentations.length >= 2) return fence;
      try {
        const data = parseDataPresentation(JSON.parse(json));
        if (!data) return fence;
        presentations.push(data);
        return "";
      } catch {
        return fence;
      }
    },
  );
  return { text: presentations.length ? prose.trim() : text, presentations };
}
