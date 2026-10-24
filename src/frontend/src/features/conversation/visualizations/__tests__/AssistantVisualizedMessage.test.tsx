import { render, screen } from "@testing-library/react";
import { AssistantVisualizedMessage } from "../AssistantVisualizedMessage";
import data from "./fixtures/completed-orders.json";
const text = "Answer\n```jai-visualization\n" + JSON.stringify(data) + "\n```";
test("Playground adapter renders markdown, line chart and total together", () => {
  const { container } = render(
    <AssistantVisualizedMessage text={text}>
      {(value) => <p>{value}</p>}
    </AssistantVisualizedMessage>,
  );
  expect(screen.getByText("Answer")).toBeInTheDocument();
  expect(screen.getByText("40", { selector: "p" })).toBeInTheDocument();
  expect(container.querySelectorAll("circle")).toHaveLength(7);
  expect(container.textContent).not.toContain("jai-visualization");
});
test("streaming keeps the source text and waits to render charts", () => {
  const { container } = render(
    <AssistantVisualizedMessage text={text} streaming>
      {(value) => <p>{value}</p>}
    </AssistantVisualizedMessage>,
  );
  expect(container.textContent).toContain("jai-visualization");
  expect(container.querySelector("svg")).toBeNull();
});
test("deduplicates structured blocks also present in the answer fence", () => {
  const { container } = render(
    <AssistantVisualizedMessage text={text} contentBlocks={[data]}>
      {(value) => <p>{value}</p>}
    </AssistantVisualizedMessage>,
  );
  expect(container.querySelectorAll("svg")).toHaveLength(1);
});
test("invalid payloads stay readable", () => {
  const invalid = "```jai-visualization\n{}\n```";
  const { container } = render(
    <AssistantVisualizedMessage text={invalid}>
      {(value) => <p>{value}</p>}
    </AssistantVisualizedMessage>,
  );
  expect(container.textContent).toBe(invalid);
});
