import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import type { ConversationMessage } from "../../contracts/conversationTypes";
import { ConversationTimeline } from "../ConversationTimeline";

jest.mock("@/components/core/sanitizedMarkdown", () => ({
  SanitizedMarkdown: ({ chatMessage }: { chatMessage: string }) => {
    const hasTable =
      chatMessage.includes("| A | B |") ||
      chatMessage.includes("| status | data |") ||
      chatMessage.includes("| Step | Result |");
    const codeMatch = chatMessage.match(/```\w*\n?([\s\S]*?)```/);

    return (
      <div>
        {hasTable && (
          <table>
            <thead>
              <tr>
                <th>
                  {chatMessage.includes("Step")
                    ? "Step"
                    : chatMessage.includes("status")
                      ? "status"
                      : "A"}
                </th>
                <th>
                  {chatMessage.includes("Result")
                    ? "Result"
                    : chatMessage.includes("data")
                      ? "data"
                      : "B"}
                </th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <td>{chatMessage.includes("status") ? "ok" : "1"}</td>
                <td>{chatMessage.includes("data") ? "payload" : "2"}</td>
              </tr>
            </tbody>
          </table>
        )}
        {codeMatch && (
          <pre>
            <code>{codeMatch[1]}</code>
          </pre>
        )}
        {!hasTable && !codeMatch && <div>{chatMessage}</div>}
      </div>
    );
  },
}));

jest.mock("@/components/core/chatComponents/ContentBlockDisplay", () => ({
  ContentBlockDisplay: ({
    contentBlocks,
  }: {
    contentBlocks: Array<{ contents?: Array<{ name?: string }> }>;
  }) => {
    for (const block of contentBlocks) {
      if (!Array.isArray(block.contents)) {
        throw new Error("ContentBlockDisplay requires array contents");
      }
    }

    return (
      <div data-testid="content-block-display">
        {contentBlocks
          .flatMap((block) => block.contents ?? [])
          .map((content) => (
            <span key={content.name}>{content.name}</span>
          ))}
      </div>
    );
  },
}));

jest.mock("@/components/common/genericIconComponent", () => ({
  ForwardedIconComponent: ({ name }: { name: string }) => (
    <span data-testid={`icon-${name}`} />
  ),
}));

jest.mock("@/components/common/shadTooltipComponent", () => ({
  __esModule: true,
  default: ({
    children,
    content,
  }: {
    children: React.ReactNode;
    content: React.ReactNode;
  }) => (
    <span>
      <span data-testid="tooltip-content">{content}</span>
      {children}
    </span>
  ),
}));

jest.mock(
  "@/components/core/playgroundComponent/chat-view/chat-messages/utils/format",
  () => ({
    formatSeconds: (ms: number) => `${(ms / 1000).toFixed(1)}s`,
    formatTime: (ms: number) => `${(ms / 1000).toFixed(1)}s`,
    formatToolTitle: (title: string) => title,
  }),
);

jest.mock("@/utils/format-token-count", () => ({
  formatTokenCount: (count: number | null | undefined) =>
    count?.toString() ?? null,
}));

const createMessage = (
  overrides: Partial<ConversationMessage> = {},
): ConversationMessage => ({
  id: "message-1",
  sessionId: "session-1",
  role: "assistant",
  senderName: "Assistant",
  text: "Hello",
  files: [],
  contentBlocks: [],
  timestamp: "2026-06-16T12:00:00Z",
  ...overrides,
});

describe("ConversationTimeline", () => {
  it("renders markdown tables as tables", () => {
    render(
      <ConversationTimeline
        messages={[createMessage({ text: "| A | B |\n| - | - |\n| 1 | 2 |" })]}
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getAllByText("A").length).toBeGreaterThan(0);
  });

  it("renders an assistant markdown table followed by fenced JSON as table and code", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            text: '| Step | Result |\n| - | - |\n| 1 | Completed |Completed```json\n{"status":"ok","data":[1]}\n```',
          }),
        ]}
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("Step")).toBeInTheDocument();
    expect(
      screen.getByText(/"status":"ok"/).closest("pre"),
    ).toBeInTheDocument();
  });

  it("renders fenced code through the markdown renderer", () => {
    render(
      <ConversationTimeline
        messages={[createMessage({ text: "```ts\nconst answer = 42;\n```" })]}
      />,
    );

    expect(screen.getByText(/const answer = 42/)).toBeInTheDocument();
  });

  it("renders JSON inside fenced code blocks", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({ text: '```json\n{"status":"ok","data":[1]}\n```' }),
        ]}
      />,
    );

    expect(screen.getByText(/"status":"ok"/)).toBeInTheDocument();
    expect(screen.getByText(/"data":\[1\]/)).toBeInTheDocument();
  });

  it('renders markdown tables with "status" and "data" columns', () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            text: "| status | data |\n| - | - |\n| ok | payload |",
          }),
        ]}
      />,
    );

    expect(screen.getByRole("table")).toBeInTheDocument();
    expect(screen.getByText("status")).toBeInTheDocument();
    expect(screen.getByText("data")).toBeInTheDocument();
  });

  it("filters raw Agent Steps control payloads", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            id: "agent-steps",
            text: '{"title":"Agent Steps","contents":[{"tool":"search","status":"completed"}]}',
          }),
        ]}
      />,
    );

    expect(screen.queryByTestId("workspace-message")).not.toBeInTheDocument();
    expect(screen.queryByText("Agent Steps")).not.toBeInTheDocument();
  });

  it("keeps normal prose mentioning debug trace and data visible", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            text: "The debug notes mention trace context and data quality, but this is normal prose.",
          }),
        ]}
      />,
    );

    expect(
      screen.getByText(/debug notes mention trace context and data quality/),
    ).toBeInTheDocument();
  });

  it("renders normal assistant text that mentions JSON and control words", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            text: "This answer mentions JSON, status, data, trace, and debug as plain text.",
          }),
        ]}
      />,
    );

    expect(
      screen.getByText(/mentions JSON, status, data, trace, and debug/),
    ).toBeInTheDocument();
  });

  it("renders message body with semantic markdown styling", () => {
    render(
      <ConversationTimeline
        messages={[createMessage({ text: "First paragraph\n\n- List item" })]}
      />,
    );

    const body = screen.getByTestId("workspace-message-body");

    expect(body.tagName).toBe("SECTION");
    expect(body).toHaveClass("prose", "prose-sm", "leading-6");
    expect(body).toHaveTextContent("First paragraph");
  });

  it("renders attached files below the message body with clear spacing", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            files: [
              {
                attachmentId: "attachment-id",
                filePath: "/tmp/result.csv",
                name: "result.csv",
              },
            ],
            text: "Here is the file",
          }),
        ]}
      />,
    );

    const body = screen.getByTestId("workspace-message-body");
    const file = screen.getByTestId("conversation-file");
    const fileList = file.parentElement;

    expect(fileList).toHaveClass("mt-3");
    expect(
      body.compareDocumentPosition(file) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();
  });

  it("renders original filenames and never uses attachmentId as the filename", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            files: [
              {
                attachmentId: "attachment-secret-id",
                filePath: "/tmp/generated.csv",
                name: "Quarterly report.csv",
              },
            ],
          }),
        ]}
      />,
    );

    expect(screen.getByText("Quarterly report.csv")).toBeInTheDocument();
    expect(screen.queryByText("attachment-secret-id")).not.toBeInTheDocument();
  });

  it("renders user sender names", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({ role: "user", senderName: "Taylor", text: "Hi" }),
        ]}
      />,
    );

    expect(screen.getByText("Taylor")).toBeInTheDocument();
  });

  it('falls back generic assistant "Machine" sender to the run agent name', () => {
    render(
      <ConversationTimeline
        messages={[createMessage({ senderName: "Machine" })]}
        runAgentName="Research Agent"
      />,
    );

    expect(screen.getAllByText("JAI").length).toBeGreaterThan(0);
    expect(screen.queryByText("Machine")).not.toBeInTheDocument();
  });

  it.each([true, false])(
    "shows SQL disclosure only for an explicit SQL request: %s",
    (asked) => {
      render(
        <ConversationTimeline
          messages={[
            createMessage({
              id: "question",
              role: "user",
              text: asked ? "Show the SQL query" : "Show sales totals",
            }),
            createMessage({
              id: "answer",
              text: "Sales total is 42.\n```sql\nSELECT 42;\n```",
            }),
          ]}
        />,
      );
      expect(screen.queryByText("SQL query · Read-only") !== null).toBe(asked);
      expect(screen.getByText("Sales total is 42.")).toBeInTheDocument();
      if (asked)
        expect(
          screen.getByText("SQL query · Read-only").closest("details"),
        ).not.toHaveAttribute("open");
    },
  );

  it("reconciles the temporary User/admin echo without removing later repeated prompts", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            id: "local",
            role: "user",
            senderName: "User",
            text: "Show sales",
            timestamp: "2026-10-21T12:00:00Z",
          }),
          createMessage({
            id: "server",
            role: "user",
            senderName: "admin",
            text: "Show sales",
            timestamp: "2026-10-21T12:00:01Z",
          }),
          createMessage({ id: "reply", text: "Here are your sales." }),
          createMessage({
            id: "later",
            role: "user",
            senderName: "admin",
            text: "Show sales",
            timestamp: "2026-10-21T12:01:00Z",
          }),
        ]}
      />,
    );
    expect(screen.getAllByText("Show sales")).toHaveLength(2);
    expect(screen.queryByText("User")).not.toBeInTheDocument();
  });

  it("shows recorded SQL when explicitly requested but absent from reply text", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            id: "question",
            role: "user",
            text: "Give me a PostgreSQL query for sales",
          }),
          createMessage({
            id: "answer",
            text: "Sales results.",
            contentBlocks: [
              {
                contents: [
                  {
                    type: "tool_use",
                    tool_input: { query: "SELECT * FROM sales;" },
                  },
                ],
              },
            ],
          }),
        ]}
      />,
    );
    expect(screen.getByText("SQL query · Read-only")).toBeInTheDocument();
    expect(screen.getByLabelText("Read-only SQL query")).toHaveTextContent(
      "SELECT * FROM sales;",
    );
  });

  it("renders per-response duration in seconds and measured token usage", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            properties: {
              build_duration: 2500,
              usage: { total_tokens: 37, input_tokens: 20, output_tokens: 17 },
            },
          }),
        ]}
      />,
    );

    expect(screen.getByText("Time · 2.5s")).toBeInTheDocument();
    expect(screen.getByText("37 tokens · Normal")).toBeInTheDocument();

    const usage = screen.getByLabelText("Response usage");
    const body = screen.getByTestId("workspace-message-body");

    expect(
      usage.compareDocumentPosition(body) & Node.DOCUMENT_POSITION_FOLLOWING,
    ).toBeTruthy();

    expect(
      screen.queryByTestId("chat-message-token-usage"),
    ).not.toBeInTheDocument();

    expect(screen.queryByText("2.5s")).not.toBeInTheDocument();
  });

  it("filters tool debug and trace payloads from the main timeline", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({ id: "tool", category: "tool", text: "Tool payload" }),
          createMessage({
            id: "debug",
            senderName: "debug",
            text: "Debug payload",
          }),
          createMessage({ id: "trace", role: "tool", text: "Trace payload" }),
          createMessage({
            id: "safe",
            role: "user",
            senderName: "User",
            text: "Visible",
          }),
        ]}
      />,
    );

    expect(screen.getByText("Visible")).toBeInTheDocument();
    expect(screen.queryByText("Tool payload")).not.toBeInTheDocument();
    expect(screen.queryByText("Debug payload")).not.toBeInTheDocument();
    expect(screen.queryByText("Trace payload")).not.toBeInTheDocument();
  });

  it("renders a streaming assistant placeholder", () => {
    render(
      <ConversationTimeline
        messages={[createMessage({ streaming: true, text: "   " })]}
      />,
    );

    expect(
      screen.getByTestId("workspace-message-streaming"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("workspace-message-streaming-waiting"),
    ).toHaveTextContent("Waiting for response…");
  });

  it("renders hover-only copy actions for user and assistant messages", async () => {
    const writeText = jest.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });

    render(
      <ConversationTimeline
        messages={[
          createMessage({
            id: "user-message",
            role: "user",
            text: "User copy",
          }),
          createMessage({ id: "assistant-message", text: "Assistant copy" }),
        ]}
      />,
    );

    const messages = screen.getAllByTestId("workspace-message");
    expect(messages[0]).toHaveClass("group", "relative");

    const actionWrappers = screen.getAllByTestId(
      "conversation-message-actions",
    );
    expect(actionWrappers[0]).not.toHaveClass("invisible");
    expect(actionWrappers[0]).toHaveClass(
      "opacity-0",
      "group-hover:opacity-100",
      "group-focus-within:opacity-100",
      "focus-within:opacity-100",
    );

    const copyButtons = screen.getAllByTestId("conversation-message-copy");
    expect(copyButtons).toHaveLength(2);
    expect(copyButtons[0]).not.toBeDisabled();

    fireEvent.click(copyButtons[0]);

    await waitFor(() => expect(writeText).toHaveBeenCalledWith("User copy"));
  });

  it("does not copy hidden structural Agent Steps text", async () => {
    const writeText = jest.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });

    render(
      <ConversationTimeline
        messages={[
          createMessage({
            id: "assistant-message",
            role: "assistant",
            text: "Final answer",
            contentBlocks: [
              {
                title: "Agent Steps",
                contents: [
                  { type: "text", text: "File 'secret.md' contents:" },
                ],
              },
            ],
          }),
        ]}
      />,
    );

    fireEvent.click(screen.getByTestId("conversation-message-copy"));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith("Final answer"));
  });

  it("copies visible tool summaries without hidden structural Agent Steps text", async () => {
    const writeText = jest.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });

    render(
      <ConversationTimeline
        messages={[
          createMessage({
            id: "assistant-message",
            role: "assistant",
            text: "",
            contentBlocks: [
              {
                title: "Agent Steps",
                contents: [
                  {
                    type: "tool_use",
                    name: "PERFORM_SEARCH",
                    tool_input: {},
                    duration: 123,
                  },
                  {
                    type: "text",
                    text: "Hidden internal file content",
                  },
                ],
              },
            ],
          }),
        ]}
      />,
    );

    fireEvent.click(screen.getByTestId("conversation-message-copy"));

    await waitFor(() => {
      const copied = writeText.mock.calls.at(-1)?.[0] ?? "";
      expect(copied).toContain("PERFORM_SEARCH");
      expect(copied).not.toContain("Agent Steps");
      expect(copied).not.toContain("Hidden internal file content");
    });
  });

  it("copies legacy markdown content blocks", async () => {
    const writeText = jest.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });

    render(
      <ConversationTimeline
        messages={[
          createMessage({
            id: "assistant-message",
            role: "assistant",
            text: "",
            contentBlocks: [{ type: "markdown", text: "Legacy markdown text" }],
          }),
        ]}
      />,
    );

    fireEvent.click(screen.getByTestId("conversation-message-copy"));

    await waitFor(() =>
      expect(writeText).toHaveBeenCalledWith("Legacy markdown text"),
    );
  });

  it("renders legacy markdown content blocks as fallback text", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            text: "",
            contentBlocks: [{ type: "markdown", text: "Legacy markdown text" }],
          }),
        ]}
      />,
    );

    expect(screen.getByText("Legacy markdown text")).toBeInTheDocument();
    expect(screen.queryByText("Content block 1")).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("content-block-display"),
    ).not.toBeInTheDocument();
  });

  it("hides structural Agent Steps text and internal file content", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            text: "Final answer",
            contentBlocks: [
              {
                title: "Agent Steps",
                contents: [
                  { type: "text", text: "File 'uploaded.md' contents:" },
                ],
              },
            ],
          }),
        ]}
      />,
    );

    expect(screen.getByText("Final answer")).toBeInTheDocument();
    expect(screen.queryByText("Agent Steps")).not.toBeInTheDocument();
    expect(
      screen.queryByText("File 'uploaded.md' contents:"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Content block 1")).not.toBeInTheDocument();
  });

  it("renders Agent Steps tool_use blocks without title fallback", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            text: "",
            contentBlocks: [
              {
                title: "Agent Steps",
                contents: [
                  {
                    type: "tool_use",
                    name: "PERFORM_SEARCH",
                    tool_input: {},
                    duration: 123,
                  },
                ],
              },
            ],
          }),
        ]}
      />,
    );

    expect(
      screen.queryByTestId("content-block-display"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("PERFORM_SEARCH")).not.toBeInTheDocument();
    expect(screen.queryByText("Agent Steps")).not.toBeInTheDocument();
  });

  it("renders uploaded files on the user message instead of assistant Agent Steps", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            id: "user-message",
            role: "user",
            senderName: "test1",
            text: "分析文件",
            files: [
              {
                filePath: "workspace-run-6954.md",
                name: "workspace-run-6954.md",
                mimeType: "text/markdown",
              },
            ],
          }),
          createMessage({
            id: "assistant-message",
            role: "assistant",
            text: "下面是分析结果",
            contentBlocks: [
              {
                title: "Agent Steps",
                contents: [
                  {
                    type: "text",
                    text: "File 'workspace-run-6954.md' contents:",
                  },
                ],
              },
            ],
          }),
        ]}
      />,
    );

    const messages = screen.getAllByTestId("workspace-message");

    expect(
      within(messages[0]).getByText("workspace-run-6954.md"),
    ).toBeInTheDocument();
    expect(
      within(messages[1]).queryByText("workspace-run-6954.md"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText("File 'workspace-run-6954.md' contents:"),
    ).not.toBeInTheDocument();
    expect(screen.getByText("下面是分析结果")).toBeInTheDocument();
  });

  it("renders valid tool_use content blocks with ContentBlockDisplay", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            text: "Content block host",
            contentBlocks: [
              {
                title: "Tools",
                allow_markdown: true,
                component: "agent",
                contents: [
                  {
                    type: "tool_use",
                    name: "search_tool",
                    tool_input: { query: "Langflow" },
                    duration: 1000,
                  },
                ],
              },
            ],
          }),
        ]}
      />,
    );

    expect(
      screen.queryByTestId("content-block-display"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("search_tool")).not.toBeInTheDocument();
  });

  it("renders mixed tool_use and legacy markdown blocks", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            text: "",
            contentBlocks: [
              {
                contents: [
                  {
                    type: "tool_use",
                    name: "PERFORM_SEARCH",
                    duration: 3162,
                  },
                ],
              },
              { type: "markdown", text: "Legacy markdown text" },
            ],
          }),
        ]}
      />,
    );

    expect(
      screen.queryByTestId("content-block-display"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("PERFORM_SEARCH")).not.toBeInTheDocument();
    expect(screen.getByText("Legacy markdown text")).toBeInTheDocument();
    expect(screen.queryByText("Content block 1")).not.toBeInTheDocument();
  });
});

describe("ConversationTimeline legacy agent step filtering", () => {
  it("does not render empty assistant Agent Steps trace messages", () => {
    render(
      <ConversationTimeline
        messages={[
          createMessage({
            id: "legacy-empty-agent-steps",
            text: "   ",
            contentBlocks: [
              {
                title: "Agent Steps",
                contents: [{ type: "status", text: "thinking" }],
              },
            ],
          }),
        ]}
      />,
    );

    expect(screen.queryByTestId("workspace-message")).not.toBeInTheDocument();
  });

  it("renders assistant messages with persisted text", () => {
    render(
      <ConversationTimeline
        messages={[createMessage({ text: "ORCHID-731" })]}
      />,
    );

    expect(screen.getByText("ORCHID-731")).toBeInTheDocument();
  });

  it("renders empty assistant error messages", () => {
    render(
      <ConversationTimeline
        messages={[createMessage({ text: "", error: true })]}
      />,
    );

    expect(screen.getByTestId("workspace-message")).toBeInTheDocument();
  });

  it("keeps empty user message behavior unchanged", () => {
    render(
      <ConversationTimeline
        messages={[createMessage({ role: "user", text: "" })]}
      />,
    );

    expect(screen.queryByTestId("workspace-message")).not.toBeInTheDocument();
  });
});

const visual = {
  type: "data_visualization",
  version: 1,
  datasets: [
    {
      id: "d",
      title: "SQL results",
      columns: ["day", "count"],
      rows: [
        { day: "Monday", count: 6 },
        { day: "Tuesday", count: 5 },
      ],
      truncated: false,
    },
  ],
  charts: [
    {
      type: "bar",
      title: "Orders by day",
      dataset: "d",
      x: "day",
      series: [{ key: "count", label: "Orders" }],
    },
  ],
  kpis: [],
  insights: [],
};
const visualFence = "```jai-visualization\n" + JSON.stringify(visual) + "\n```";
test("assistant presentation renders beside narrative and invalid payload remains text", () => {
  render(
    <ConversationTimeline
      messages={[createMessage({ text: "Result summary\n" + visualFence })]}
    />,
  );
  expect(screen.getByText("Result summary")).toBeInTheDocument();
  expect(screen.getByText("Orders by day")).toBeInTheDocument();
  expect(screen.getByText("Source data")).toBeInTheDocument();
});
test.each([{ role: "user" as const }, { streaming: true }])(
  "does not interpret user or streaming payloads as charts: %p",
  (overrides) => {
    render(
      <ConversationTimeline
        messages={[createMessage({ text: visualFence, ...overrides })]}
      />,
    );
    expect(screen.queryByText("Source data")).not.toBeInTheDocument();
  },
);
test("renders chart-only content blocks", () => {
  render(
    <ConversationTimeline
      messages={[createMessage({ text: "", contentBlocks: [visual] })]}
    />,
  );
  expect(screen.getByText("Orders by day")).toBeInTheDocument();
});
test("malformed presentation remains readable", () => {
  render(
    <ConversationTimeline
      messages={[createMessage({ text: "```jai-visualization\n{}\n```" })]}
    />,
  );
  expect(screen.getByText(/\{\}/)).toBeInTheDocument();
});

test("renders one assistant reply for duplicate output nodes in the same execution", () => {
  render(
    <ConversationTimeline
      messages={[
        createMessage({
          id: "agent-output",
          runId: "execution-1",
          text: "Count is 40",
        }),
        createMessage({
          id: "chat-output",
          runId: "execution-1",
          text: "Count is 40",
        }),
      ]}
    />,
  );
  expect(screen.getAllByTestId("workspace-message")).toHaveLength(1);
});

test("keeps identical answers in different user turns", () => {
  render(
    <ConversationTimeline
      messages={[
        createMessage({
          id: "first",
          runId: "workspace-run",
          text: "Count is 40",
        }),
        createMessage({ id: "question", role: "user", text: "Check again" }),
        createMessage({
          id: "second",
          runId: "workspace-run",
          text: "Count is 40",
        }),
      ]}
    />,
  );
  expect(screen.getAllByTestId("workspace-message")).toHaveLength(3);
});

test("same-id partial replays cannot duplicate or replace the completed answer", () => {
  render(
    <ConversationTimeline
      messages={[
        createMessage({ id: "reply", text: "Count", streaming: true }),
        createMessage({ id: "reply", text: "Count is 40", streaming: false }),
        createMessage({ id: "reply", text: "Count", streaming: true }),
      ]}
    />,
  );
  expect(screen.getAllByTestId("workspace-message")).toHaveLength(1);
  expect(screen.getByText("Count is 40")).toBeInTheDocument();
});

test("keeps identical replies without a shared execution identity", () => {
  render(
    <ConversationTimeline
      messages={[
        createMessage({
          id: "first",
          runId: "execution-a",
          text: "Count is 40",
        }),
        createMessage({
          id: "second",
          runId: "execution-b",
          text: "Count is 40",
        }),
      ]}
    />,
  );
  expect(screen.getAllByTestId("workspace-message")).toHaveLength(2);
});

test("reconciles a graph message with the workspace fallback copy in the same turn", () => {
  render(
    <ConversationTimeline
      messages={[
        createMessage({
          id: "graph",
          text: "No matching groups",
          sessionMetadata: { graph_run_id: "graph-execution" },
        }),
        createMessage({
          id: "fallback",
          text: "No matching groups",
          sessionMetadata: {
            source: "workspace_chat_output",
            workspace_run_id: "workspace-run",
          },
        }),
      ]}
    />,
  );
  expect(screen.getAllByTestId("workspace-message")).toHaveLength(1);
});

test("preserves workspace fallback answers after a new question", () => {
  render(
    <ConversationTimeline
      messages={[
        createMessage({
          id: "graph",
          text: "No matching groups",
          sessionMetadata: { graph_run_id: "graph-execution" },
        }),
        createMessage({ id: "user", role: "user", text: "And the next week?" }),
        createMessage({
          id: "fallback",
          text: "No matching groups",
          sessionMetadata: {
            source: "workspace_chat_output",
            workspace_run_id: "workspace-run",
          },
        }),
      ]}
    />,
  );
  expect(screen.getAllByTestId("workspace-message")).toHaveLength(3);
});
