import { Chart } from "./Chart";
import type { DataPresentation } from "./presentation";

const tones = {
  neutral: "border-primary/30 bg-primary/10",
  positive: "border-border bg-success-background text-success-foreground",
  negative: "border-destructive/30 bg-destructive/10",
  warning: "border-warning/30 bg-warning/10",
};
const display = (value: unknown) =>
  value === null ? "Not available" : String(value);

export function ConversationVisualizations({
  presentation,
}: {
  presentation: DataPresentation;
}) {
  return (
    <div
      className="not-prose my-4 grid min-w-0 gap-4"
      aria-label="Data visualizations"
    >
      {presentation.kpis.length > 0 && (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {presentation.kpis.map((k, i) => {
            const dataset = presentation.datasets.find(
              (d) => d.id === k.dataset,
            )!;
            return (
              <div key={i} className={`rounded-xl border p-4 ${tones[k.tone]}`}>
                <p className="text-xs font-medium">{k.label}</p>
                <p className="mt-1 break-all text-2xl font-semibold">
                  {display(dataset.rows[k.row][k.column])}
                </p>
                <p className="text-xs text-muted-foreground">
                  {k.tone} · {dataset.title}
                  {dataset.truncated ? " · Partial result" : ""}
                </p>
              </div>
            );
          })}
        </div>
      )}
      {presentation.charts.map((c, i) => (
        <Chart
          key={i}
          chart={c}
          dataset={presentation.datasets.find((d) => d.id === c.dataset)!}
        />
      ))}
      {presentation.insights.map((insight, i) => (
        <p
          key={i}
          className={`m-0 rounded-lg border px-4 py-3 text-sm ${tones[insight.tone]}`}
        >
          <strong className="capitalize">{insight.tone}: </strong>
          {insight.text}
        </p>
      ))}
      <details className="rounded-lg border border-border p-3">
        <summary className="cursor-pointer text-sm font-medium">
          Source data
        </summary>
        {presentation.datasets.map((d) => (
          <div key={d.id} className="mt-3 overflow-x-auto">
            <p className="text-xs">
              {d.title} · {d.rows.length} rows
              {d.truncated ? " · Partial result" : ""}
            </p>
            <table className="w-full text-left text-xs">
              <thead>
                <tr>
                  {d.columns.map((c) => (
                    <th key={c} className="border-b p-2">
                      {c}
                    </th>
                  ))}
                </tr>
              </thead>
              <tbody>
                {d.rows.map((row, i) => (
                  <tr key={i}>
                    {d.columns.map((c) => (
                      <td key={c} className="whitespace-nowrap border-b p-2">
                        {display(row[c])}
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ))}
      </details>
    </div>
  );
}
