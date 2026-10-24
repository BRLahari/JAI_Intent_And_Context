import { render, screen } from "@testing-library/react";
import { SanitizedMarkdown } from ".";

jest.mock("react-markdown", () => ({
  __esModule: true,
  default: ({ components, children }) => {
    const Paragraph = components.p;
    const Code = components.code;
    const Pre = components.pre;
    return children === "inline" ? (
      <Paragraph>
        <Code>table_name</Code>
      </Paragraph>
    ) : (
      <Pre
        node={{
          children: [
            {
              type: "element",
              tagName: "code",
              properties: {
                className: children === "fenced" ? ["language-sql"] : [],
              },
              children: [{ type: "text", value: "SELECT 1;\n" }],
            },
          ],
        }}
      />
    );
  },
}));

jest.mock("@/components/core/codeTabsComponent", () => ({
  __esModule: true,
  default: ({ language, code }) => (
    <div data-testid="code-block" data-language={language}>
      <pre>{code}</pre>
    </div>
  ),
}));

it("keeps inline code inside a paragraph without adding a pre element", () => {
  const { container } = render(
    <SanitizedMarkdown chatMessage="inline" isEmpty={false} />,
  );
  expect(container.querySelector("p code")).toHaveTextContent("table_name");
  expect(container.querySelector("p pre, p div")).toBeNull();
  expect(screen.queryByTestId("code-block")).not.toBeInTheDocument();
});

it.each(["fenced", "unlabelled"])(
  "renders %s blocks outside paragraphs",
  (message) => {
    const { container } = render(
      <SanitizedMarkdown chatMessage={message} isEmpty={false} />,
    );
    expect(screen.getByTestId("code-block")).toHaveTextContent("SELECT 1;");
    expect(screen.getByTestId("code-block")).toHaveAttribute(
      "data-language",
      message === "fenced" ? "sql" : "",
    );
    expect(container.querySelector("p pre, pre pre")).toBeNull();
  },
);
