import type { ConversationMessage } from "@/features/conversation/contracts/conversationTypes";
import { upsertConversationMessage } from "./workspaceConversationCache";

const createMessage = (
  overrides: Partial<ConversationMessage> = {},
): ConversationMessage => ({
  id: "message-1",
  sessionId: "session-1",
  role: "user",
  senderName: "User",
  text: "Analyze file",
  files: [],
  contentBlocks: [],
  timestamp: "2026-06-16T12:00:00Z",
  ...overrides,
});

describe("workspaceConversationCache", () => {
  it("preserves optimistic user files when the server duplicate has no files", () => {
    const file = {
      filePath: "workspace-run-6954.md",
      name: "uploaded-report.md",
      mimeType: "text/markdown",
    };

    const result = upsertConversationMessage(
      [createMessage({ id: "optimistic", files: [file] })],
      createMessage({ id: "server", files: [] }),
    );

    expect(result).toHaveLength(1);
    expect(result?.[0]).toMatchObject({ id: "server", files: [file] });
  });

  it("merges matching runtime file paths without losing display names", () => {
    const result = upsertConversationMessage(
      [
        createMessage({
          id: "optimistic",
          files: [
            {
              filePath: "workspace-run-6954.md",
              name: "Quarterly analysis.md",
              mimeType: "text/markdown",
            },
          ],
        }),
      ],
      createMessage({
        id: "server",
        files: [
          {
            filePath: "workspace-run-6954.md",
            name: "workspace-run-6954.md",
          },
        ],
      }),
    );

    expect(result?.[0].files).toEqual([
      {
        filePath: "workspace-run-6954.md",
        name: "Quarterly analysis.md",
        mimeType: "text/markdown",
      },
    ]);
  });
});
