import { render, screen, within } from "@testing-library/react";
import { workspaceDarkTheme } from "../theme";
import { InspectorConversationSection } from "./InspectorConversationSection";

jest.mock("react-markdown", () => ({
  __esModule: true,
  default: ({
    children,
    components = {},
    urlTransform,
  }: {
    children: string;
    components?: Record<
      string,
      (props: Record<string, unknown>) => JSX.Element
    >;
    urlTransform?: (url: string) => string | undefined;
  }) => {
    const nodes: JSX.Element[] = [];
    const text = String(children);
    const linkMatch = text.match(/\[([^\]]+)\]\(([^)]+)\)/);
    const imageMatch = text.match(/!\[([^\]]*)\]\(([^)]+)\)/);
    const codeMatch = text.match(/```(\w+)?\n([\s\S]*?)```/);
    const pushNode = (key: string, node: JSX.Element) => {
      nodes.push(<span key={key}>{node}</span>);
    };

    if (linkMatch) {
      const href = urlTransform?.(linkMatch[2]);
      pushNode(
        "link",
        components.a?.({
          href,
          children: linkMatch[1],
        }) ?? <a href={href}>{linkMatch[1]}</a>,
      );
    }

    if (imageMatch) {
      pushNode(
        "image",
        components.img?.({
          src: imageMatch[2],
          alt: imageMatch[1],
        }) ?? <img src={imageMatch[2]} alt={imageMatch[1]} />,
      );
    }

    if (codeMatch) {
      pushNode(
        "code",
        components.code?.({
          className: codeMatch[1] ? `language-${codeMatch[1]}` : undefined,
          children: codeMatch[2],
        }) ?? <code>{codeMatch[2]}</code>,
      );
    }

    if (nodes.length === 0) {
      nodes.push(<p key="paragraph">{text}</p>);
    }

    return <div data-testid="controlled-markdown">{nodes}</div>;
  },
}));

describe("InspectorConversationSection", () => {
  it("renders compact oldest-to-newest transcript rows with date separators and safe metadata", () => {
    render(
      <InspectorConversationSection
        section={{
          isLoading: false,
          data: {
            messages: [
              {
                role: "user",
                senderLabel: "You",
                body: ["Hello from the client"],
                timestamp: "2026-07-10T23:55:00.000Z",
                status: "complete",
                attachmentNames: ["brief.pdf"],
              },
              {
                role: "assistant",
                senderLabel: "Assistant",
                body: ["Answer on the next day"],
                timestamp: "2026-07-11T00:05:00.000Z",
                status: "streaming",
                attachmentNames: [],
              },
            ],
          },
        }}
        theme={workspaceDarkTheme}
        sessionState="persisted-run"
      />,
    );

    const transcript = screen.getByRole("log", {
      name: "Selected conversation transcript",
    });

    expect(within(transcript).getByText("You")).toBeInTheDocument();
    expect(within(transcript).getByText("Assistant")).toBeInTheDocument();
    expect(within(transcript).getByText("Hello from the client")).toBeVisible();
    expect(
      within(transcript).getByText("Answer on the next day"),
    ).toBeVisible();
    expect(within(transcript).getByText("Streaming")).toBeVisible();
    expect(within(transcript).getByText("brief.pdf")).toBeVisible();
    expect(transcript.querySelectorAll("time[datetime]")).toHaveLength(2);
    expect(transcript.textContent).toContain("July");
    expect(transcript.textContent).toContain("2026");
  });

  it("enforces restrictive Markdown URL, media, and code policy through component overrides", () => {
    render(
      <InspectorConversationSection
        section={{
          isLoading: false,
          data: {
            messages: [
              {
                role: "assistant",
                senderLabel: "Assistant",
                body: [
                  [
                    "[safe](https://example.com)",
                    "[unsafe](javascript:alert(1))",
                    "![alt text](https://tracker.example/pixel.png)",
                    "```ts\nconst value = 1;\n```",
                  ].join("\n"),
                ],
                status: "complete",
                attachmentNames: [],
              },
            ],
          },
        }}
        theme={workspaceDarkTheme}
        sessionState="persisted-run"
      />,
    );

    const transcript = screen.getByRole("log", {
      name: "Selected conversation transcript",
    });
    const safeLink = within(transcript).getByRole("link", { name: "safe" });

    expect(safeLink).toHaveAttribute("href", "https://example.com");
    expect(safeLink).toHaveAttribute("target", "_blank");
    expect(safeLink).toHaveAttribute("rel", "noopener noreferrer");
    expect(transcript.querySelector('a[href^="javascript:"]')).toBeNull();
    expect(
      transcript.querySelector("img, video, audio, source, iframe"),
    ).toBeNull();
    expect(within(transcript).getByText("alt text")).toBeInTheDocument();
    expect(within(transcript).getByText("ts")).toBeInTheDocument();
    expect(
      within(transcript).getByText("const value = 1;"),
    ).toBeInTheDocument();
    expect(within(transcript).queryByRole("button")).not.toBeInTheDocument();
  });

  it("does not expose mutation controls, raw errors, paths, ids, or hidden reasoning in the transcript subtree", () => {
    render(
      <InspectorConversationSection
        section={{
          isLoading: false,
          data: {
            messages: [
              {
                role: "assistant",
                senderLabel: "Assistant",
                body: ["Visible answer"],
                timestamp: "2026-07-10T12:00:00.000Z",
                status: "failed",
                attachmentNames: ["report.pdf"],
              },
            ],
          },
        }}
        theme={workspaceDarkTheme}
        sessionState="persisted-run"
      />,
    );

    const transcript = screen.getByRole("log", {
      name: "Selected conversation transcript",
    });

    expect(within(transcript).getByText("Failed")).toBeVisible();
    expect(within(transcript).queryByRole("button")).not.toBeInTheDocument();
    expect(
      within(transcript).queryByText(/rollback|download|copy|retry/i),
    ).not.toBeInTheDocument();
    for (const forbidden of [
      "raw backend stack",
      "run-",
      "message-",
      "C:\\",
      "/tmp/",
      "private chain of thought",
    ]) {
      expect(transcript.textContent).not.toContain(forbidden);
      expect(transcript.innerHTML).not.toContain(forbidden);
    }
  });
});
