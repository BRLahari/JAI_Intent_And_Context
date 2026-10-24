import { useState } from "react";
import {
  numericValue,
  type PresentationChart,
  type PresentationDataset,
} from "./presentation";
const colors = [
  "hsl(var(--primary))",
  "var(--status-blue)",
  "hsl(var(--warning))",
  "hsl(var(--destructive))",
];
const display = (value: unknown) =>
  value === null ? "Not available" : String(value);
export function Chart({
  chart,
  dataset,
}: {
  chart: PresentationChart;
  dataset: PresentationDataset;
}) {
  const [detail, setDetail] = useState("");
  const width = Math.max(600, dataset.rows.length * 65);
  const height = 260;
  const left = 70;
  const step = (width - left - 25) / dataset.rows.length;
  const values = dataset.rows.flatMap((row) =>
    chart.series
      .map((s) => numericValue(row[s.key]))
      .filter((v): v is number => v !== undefined),
  );
  const sums = dataset.rows.flatMap((row) => [
    chart.series.reduce(
      (sum, s) => sum + Math.max(0, numericValue(row[s.key]) ?? 0),
      0,
    ),
    chart.series.reduce(
      (sum, s) => sum + Math.min(0, numericValue(row[s.key]) ?? 0),
      0,
    ),
  ]);
  const extent = chart.type === "stacked_bar" ? sums : values;
  const min = Math.min(0, ...extent);
  const upper = Math.max(0, ...extent);
  const max = upper === min ? min + 1 : upper;
  const range = max - min;
  const y = (v: number) => 20 + ((max - v) / range) * (height - 65);
  const x = (i: number) => left + step * (i + 0.5);
  const compact = (v: number) =>
    Intl.NumberFormat(undefined, {
      notation: "compact",
      maximumFractionDigits: 2,
    }).format(v);
  return (
    <figure className="m-0 rounded-xl border border-border bg-background p-4">
      <figcaption className="mb-2 font-semibold">
        {chart.title}
        {chart.unit ? ` (${chart.unit})` : ""}
      </figcaption>
      <div className="flex flex-wrap gap-4 text-xs">
        {chart.series.map((s, i) => (
          <span key={s.key}>
            <span
              aria-hidden="true"
              style={{ background: colors[i] }}
              className="mr-1 inline-block h-2 w-2 rounded-full"
            />
            {s.label}
          </span>
        ))}
      </div>
      <div className="overflow-x-auto">
        <svg
          viewBox={`0 0 ${width} ${height}`}
          style={{ minWidth: width }}
          className="w-full"
          role="group"
          aria-label={`${chart.title}. Focus a data point for its value; all values are in Source data.`}
        >
          {[0, 1, 2, 3, 4].map((i) => {
            const value = min + (range * i) / 4;
            return (
              <g key={i}>
                <line
                  x1={left}
                  x2={width - 20}
                  y1={y(value)}
                  y2={y(value)}
                  stroke="currentColor"
                  opacity=".12"
                />
                <text
                  x={left - 8}
                  y={y(value) + 4}
                  textAnchor="end"
                  fill="currentColor"
                  fontSize="11"
                >
                  {compact(value)}
                </text>
              </g>
            );
          })}
          <line
            x1={left}
            x2={width - 20}
            y1={y(0)}
            y2={y(0)}
            stroke="currentColor"
            opacity=".4"
          />
          {chart.type === "line" &&
            chart.series.map((s, j) => {
              let path = "";
              let connected = false;
              dataset.rows.forEach((row, i) => {
                const v = numericValue(row[s.key]);
                if (v === undefined) {
                  connected = false;
                  return;
                }
                path += `${connected ? "L" : "M"}${x(i)},${y(v)} `;
                connected = true;
              });
              return (
                <path
                  key={s.key}
                  d={path}
                  fill="none"
                  stroke={colors[j]}
                  strokeWidth="2.5"
                />
              );
            })}
          {dataset.rows.map((row, i) => {
            let positive = 0;
            let negative = 0;
            return (
              <g key={i}>
                <text
                  x={x(i)}
                  y={height - 18}
                  textAnchor="middle"
                  fill="currentColor"
                  fontSize="10"
                >
                  <title>{display(row[chart.x])}</title>
                  {display(row[chart.x]).slice(0, 12)}
                </text>
                {chart.series.map((s, j) => {
                  const v = numericValue(row[s.key]);
                  if (v === undefined) return null;
                  const description = `${display(row[chart.x])} · ${s.label}: ${display(row[s.key])}${chart.unit ? ` ${chart.unit}` : ""}`;
                  let start = 0;
                  if (chart.type === "stacked_bar") {
                    start = v >= 0 ? positive : negative;
                    if (v >= 0) positive += v;
                    else negative += v;
                  }
                  const barWidth =
                    (step * 0.7) /
                    (chart.type === "stacked_bar" ? 1 : chart.series.length);
                  const props = {
                    tabIndex: 0,
                    role: "img",
                    "aria-label": description,
                    onMouseEnter: () => setDetail(description),
                    onFocus: () => setDetail(description),
                  };
                  return chart.type === "line" ? (
                    <circle
                      {...props}
                      key={s.key}
                      cx={x(i)}
                      cy={y(v)}
                      r="4"
                      fill={colors[j]}
                    >
                      <title>{description}</title>
                    </circle>
                  ) : (
                    <rect
                      {...props}
                      key={s.key}
                      x={
                        x(i) -
                        step * 0.35 +
                        (chart.type === "stacked_bar" ? 0 : j * barWidth)
                      }
                      y={Math.min(y(start), y(start + v))}
                      width={barWidth - 1}
                      height={Math.max(1, Math.abs(y(start) - y(start + v)))}
                      fill={colors[j]}
                      rx="2"
                    >
                      <title>{description}</title>
                    </rect>
                  );
                })}
              </g>
            );
          })}
        </svg>
      </div>
      <p aria-live="polite" className="min-h-5 text-xs text-muted-foreground">
        {detail || "Hover or focus a data point to inspect its value."}
      </p>
      <p className="text-xs text-muted-foreground">
        Source: {dataset.title}
        {dataset.truncated ? " · Partial result; totals may be incomplete" : ""}
      </p>
    </figure>
  );
}
