import { fireEvent, render, screen } from "@testing-library/react";
import { ConversationVisualizations } from "../ConversationVisualizations";
import {
  extractDataPresentations,
  numericValue,
  parseDataPresentation,
  type DataPresentation,
} from "../presentation";
const fixture = (): DataPresentation => ({
  type: "data_visualization",
  version: 1,
  datasets: [
    {
      id: "sales",
      title: "SQL results",
      columns: ["day", "sales"],
      rows: [
        { day: "Monday", sales: "100.25" },
        { day: "Tuesday", sales: null },
        { day: "Wednesday", sales: -25 },
      ],
      truncated: true,
    },
  ],
  charts: [
    {
      type: "line",
      title: "Sales by day",
      dataset: "sales",
      x: "day",
      series: [{ key: "sales", label: "Sales" }],
      unit: "USD",
    },
  ],
  kpis: [
    {
      label: "Monday sales",
      dataset: "sales",
      row: 0,
      column: "sales",
      tone: "neutral",
    },
  ],
  insights: [{ text: "Tuesday data is missing.", tone: "warning" }],
});
test("validates numeric strings without treating NULL, blank or booleans as zero", () => {
  expect(numericValue("100.25")).toBe(100.25);
  for (const v of [null, true, "", "1,000", "Infinity", "1e309"])
    expect(numericValue(v)).toBeUndefined();
});
test("rejects broken references and ambiguous stacked missing values", () => {
  const data = fixture();
  expect(parseDataPresentation(data)).toBeDefined();
  data.kpis[0].row = 99;
  expect(parseDataPresentation(data)).toBeUndefined();
  data.kpis[0].row = 0;
  data.charts[0].type = "stacked_bar";
  expect(parseDataPresentation(data)).toBeUndefined();
  data.charts[0].type = "line";
  data.charts[0].series[0].key = "invented";
  expect(parseDataPresentation(data)).toBeUndefined();
});
test("only extracts complete valid fences and preserves malformed output", () => {
  const fence = "```jai-visualization\n" + JSON.stringify(fixture()) + "\n```";
  expect(extractDataPresentations("Summary\n" + fence)).toEqual({
    text: "Summary",
    presentations: [parseDataPresentation(fixture())],
  });
  for (const text of [
    "```jai-visualization\n{",
    "```jai-visualization\n{}\n```",
    fence.slice(0, -3),
  ])
    expect(extractDataPresentations(text).text).toBe(text);
});
test("renders source values, missing values, partial status and interactive points", () => {
  const { container } = render(
    <ConversationVisualizations
      presentation={parseDataPresentation(fixture())!}
    />,
  );
  expect(screen.queryByText("Monday sales")).not.toBeInTheDocument();
  expect(screen.getByText("Not available")).toBeInTheDocument();
  expect(screen.getByText(/Partial result; totals/)).toBeInTheDocument();
  const point = screen.getByRole("img", { name: "Monday · Sales: 100.25 USD" });
  fireEvent.focus(point);
  expect(
    screen.getByText("Monday · Sales: 100.25 USD", { selector: "p" }),
  ).toBeInTheDocument();
  expect(
    container.querySelector("path")?.getAttribute("d")?.match(/M/g),
  ).toHaveLength(2);
  expect(container.querySelectorAll("circle")).toHaveLength(2);
});
test.each(["bar", "stacked_bar"] as const)(
  "renders signed %s values without NaN geometry",
  (type) => {
    const data = fixture();
    data.charts[0].type = type;
    data.datasets[0].rows.splice(1, 1);
    const { container } = render(
      <ConversationVisualizations presentation={data} />,
    );
    expect(container.querySelectorAll("rect")).toHaveLength(2);
    expect(container.innerHTML).not.toContain("NaN");
  },
);

test("summary cards use dedicated one-row datasets and retain exact decimals", () => {
  const data = fixture();
  data.datasets[0].rows = [data.datasets[0].rows[0]];
  const parsed = parseDataPresentation(data)!;
  render(<ConversationVisualizations presentation={parsed} />);
  expect(screen.getByText("Monday sales")).toBeInTheDocument();
  expect(screen.getByText("100.25", { selector: "p" })).toBeInTheDocument();
});

test("treats data and insight markup as text, never executable content", () => {
  const data = fixture();
  data.insights[0].text = '<script>alert("x")</script>';
  data.datasets[0].rows[0].day = "<img src=x onerror=alert(1)>";
  const { container } = render(
    <ConversationVisualizations presentation={parseDataPresentation(data)!} />,
  );
  expect(container.querySelector("script, img")).toBeNull();
  expect(screen.getByText(data.insights[0].text)).toBeInTheDocument();
});

test("renders the locally executed workflow payload with the database-checked total", () => {
  const recorded = require("./fixtures/completed-orders.json");
  const presentation = parseDataPresentation(recorded)!;
  expect(presentation).toBeDefined();
  expect(
    presentation.datasets[0].rows.map((row) =>
      Number(row.completed_order_count),
    ),
  ).toEqual([6, 6, 6, 5, 6, 6, 5]);
  const { container } = render(
    <ConversationVisualizations presentation={presentation} />,
  );
  expect(screen.getByText("40", { selector: "p" })).toBeInTheDocument();
  expect(container.querySelectorAll("circle")).toHaveLength(7);
  expect(screen.getByText("Source data")).toBeInTheDocument();
});

test("renders the reported KPI title alias with an omitted optional tone", () => {
  const payload = require("./fixtures/reported-kpi-title.json");
  const result = extractDataPresentations(
    "Summary\n```jai-visualization\n" + JSON.stringify(payload) + "\n```",
  );
  expect(result.text).toBe("Summary");
  expect(result.presentations).toHaveLength(1);
  expect(result.presentations[0].kpis[0].tone).toBe("neutral");
  const { container } = render(
    <ConversationVisualizations presentation={result.presentations[0]} />,
  );
  expect(screen.getByText("40", { selector: "p" })).toBeInTheDocument();
  expect(container.querySelectorAll("circle")).toHaveLength(7);
});

test("renders all 15 bars from the reported single-y showroom comparison", () => {
  const payload = require("./fixtures/reported-showroom-bar.json");
  const result = extractDataPresentations(
    "Summary\n```jai-visualization\n" + JSON.stringify(payload) + "\n```",
  );
  expect(result.text).toBe("Summary");
  expect(result.presentations).toHaveLength(1);
  expect(result.presentations[0].charts[0].series).toEqual([
    { key: "completed_order_count", label: "completed_order_count" },
  ]);
  const { container } = render(
    <ConversationVisualizations presentation={result.presentations[0]} />,
  );
  expect(container.querySelectorAll("rect")).toHaveLength(15);
  expect(
    screen.getByRole("img", {
      name: "Brooklyn Flagship Showroom · completed_order_count: 57",
    }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("img", {
      name: "Chicago Flagship Showroom · completed_order_count: 40",
    }),
  ).toBeInTheDocument();
});

test.each(["missing_column", "day"])(
  "single-y shorthand still rejects invalid numeric column %s",
  (y) => {
    const data = fixture();
    const payload = {
      ...data,
      charts: [
        { type: "bar", title: "Invalid series", dataset: "sales", x: "day", y },
      ],
    };
    expect(parseDataPresentation(payload)).toBeUndefined();
  },
);

test("renders the actual live deterministic formatter output", () => {
  const payload = require("./fixtures/live-formatter.json");
  const presentation = parseDataPresentation(payload)!;
  expect(presentation).toBeDefined();
  const { container } = render(
    <ConversationVisualizations presentation={presentation} />,
  );
  expect(container.querySelectorAll("circle")).toHaveLength(7);
  expect(screen.getByText("40", { selector: "p" })).toBeInTheDocument();
});
