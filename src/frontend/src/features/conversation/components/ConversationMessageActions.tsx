import { Check, Copy } from "lucide-react";
import { useCallback, useMemo, useState } from "react";
import type { ConversationMessage } from "../contracts/conversationTypes";
import { getConversationMessageBody } from "../utils/normalizeConversationMessage";

type ConversationMessageActionsProps = {
  message: ConversationMessage;
};

const STRUCTURAL_BLOCK_TITLES = new Set(["agent steps"]);

const normalizeBlockTitle = (value: unknown) =>
  typeof value === "string"
    ? value.trim().toLowerCase().replace(/[\s_-]+/g, " ")
    : "";

const isStructuralBlockTitle = (value: unknown) =>
  STRUCTURAL_BLOCK_TITLES.has(normalizeBlockTitle(value));

const stringifyContentValue = (value: unknown): string | undefined => {
  if (typeof value === "string") {
    return value;
  }

  if (value == null) {
    return undefined;
  }

  try {
    return JSON.stringify(value, null, 2);
  } catch {
    return String(value);
  }
};

const summarizeContentBlocks = (message: ConversationMessage) =>
  message.contentBlocks.flatMap((block) => {
    const summaries: string[] = [];
    const isStructuralBlock = isStructuralBlockTitle(block.title);

    if (
      !isStructuralBlock &&
      typeof block.title === "string" &&
      block.title.trim()
    ) {
      summaries.push(block.title);
    }

    if (Array.isArray(block.contents)) {
      for (const content of block.contents) {
        if (!content || typeof content !== "object" || Array.isArray(content)) {
          continue;
        }

        const record = content as Record<string, unknown>;
        const type = typeof record.type === "string" ? record.type : undefined;
        const name = typeof record.name === "string" ? record.name : undefined;
        const isToolUse = type === "tool_use";

        if (isStructuralBlock && !isToolUse) {
          continue;
        }

        const label = [type, name].filter(Boolean).join(": ");
        if (label) {
          summaries.push(label);
        }

        const summaryKeys = isStructuralBlock
          ? ["tool_input", "output"]
          : [
              "text",
              "content",
              "message",
              "tool_input",
              "output",
              "error",
            ];

        for (const key of summaryKeys) {
          const summary = stringifyContentValue(record[key]);
          if (summary?.trim()) {
            summaries.push(`${key}: ${summary}`);
          }
        }
      }
    }

    return summaries;
  });

export function getConversationMessageCopyText(message: ConversationMessage) {
  const parts = [
    ...getConversationMessageBody(message),
    ...summarizeContentBlocks(message),
    ...message.files.map((file) => file.name || file.filePath).filter(Boolean),
  ];

  return parts.join("\n\n").trim();
}

export function ConversationMessageActions({
  message,
}: ConversationMessageActionsProps) {
  const [copied, setCopied] = useState(false);
  const copyText = useMemo(
    () => getConversationMessageCopyText(message),
    [message],
  );

  const handleCopy = useCallback(async () => {
    if (!copyText) {
      return;
    }

    await navigator.clipboard?.writeText(copyText);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1200);
  }, [copyText]);

  return (
    <div className="inline-flex items-center rounded-md border border-border bg-background/80 shadow-sm">
      <button
        aria-label={copied ? "Copied message" : "Copy message"}
        className="inline-flex h-7 items-center gap-1 rounded-md px-2 text-xs text-muted-foreground transition-colors hover:bg-muted hover:text-foreground focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:cursor-not-allowed disabled:opacity-50"
        data-testid="conversation-message-copy"
        disabled={!copyText}
        type="button"
        onClick={handleCopy}
      >
        {copied ? (
          <Check className="h-3.5 w-3.5" />
        ) : (
          <Copy className="h-3.5 w-3.5" />
        )}
        {copied ? "Copied" : "Copy"}
      </button>
    </div>
  );
}
