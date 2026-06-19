import type { ConversationMessage } from "../contracts/conversationTypes";
import {
  isGenericAssistantName,
  resolveConversationDisplayName,
} from "./resolveConversationDisplayName";

const message = (
  overrides: Partial<ConversationMessage>,
): Pick<ConversationMessage, "role" | "senderName"> => ({
  role: "unknown",
  senderName: "",
  ...overrides,
});

describe("resolveConversationDisplayName", () => {
  it("prefers user sender, then current user, then User fallback", () => {
    expect(
      resolveConversationDisplayName({
        message: message({ role: "user", senderName: "Pat" }),
        currentUserName: "Current User",
      }),
    ).toBe("Pat");
    expect(
      resolveConversationDisplayName({
        message: message({ role: "user", senderName: "" }),
        currentUserName: "Current User",
      }),
    ).toBe("Current User");
    expect(
      resolveConversationDisplayName({ message: message({ role: "user" }) }),
    ).toBe("User");
  });

  it("uses meaningful assistant sender names before run agent names", () => {
    expect(
      resolveConversationDisplayName({
        message: message({ role: "assistant", senderName: "Research Agent" }),
        runAgentName: "Workspace Agent",
      }),
    ).toBe("Research Agent");
  });

  it("replaces generic and placeholder assistant names with run agent name or AI", () => {
    expect(isGenericAssistantName("assistant")).toBe(true);
    expect(
      resolveConversationDisplayName({
        message: message({ role: "assistant", senderName: "assistant" }),
        runAgentName: "Workspace Agent",
      }),
    ).toBe("Workspace Agent");
    expect(
      resolveConversationDisplayName({
        message: message({ role: "assistant", senderName: "-" }),
        runAgentName: "-",
      }),
    ).toBe("AI");
  });

  it("falls back tool and unknown display names", () => {
    expect(
      resolveConversationDisplayName({ message: message({ role: "tool" }) }),
    ).toBe("Tool");
    expect(
      resolveConversationDisplayName({ message: message({ role: "unknown" }) }),
    ).toBe("Message");
  });
});
