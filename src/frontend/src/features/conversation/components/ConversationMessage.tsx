import { cn } from "@/utils/utils";
import type { ConversationMessage as ConversationMessageType } from "../contracts/conversationTypes";
import { getConversationMessageBody } from "../utils/normalizeConversationMessage";
import { resolveConversationDisplayName } from "../utils/resolveConversationDisplayName";
import { ConversationFileList } from "./ConversationFileList";
import { ConversationMessageHeader } from "./ConversationMessageHeader";

export type ConversationMessageProps = {
  message: ConversationMessageType;
  currentUserName?: string | null;
  runAgentName?: string | null;
  className?: string;
};

const getAvatarInitials = (
  message: ConversationMessageType,
  displayName: string,
) => {
  if (message.role === "user") {
    return "U";
  }

  if (message.role === "assistant") {
    return "AI";
  }

  const initials = displayName
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part.at(0)?.toUpperCase())
    .join("");

  return initials || "?";
};

const isMarkdownTable = (text: string) =>
  text
    .trim()
    .split("\n")
    .some((line) =>
      /^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)+\|?\s*$/.test(line),
    );

const parseMarkdownTableRows = (text: string) =>
  text
    .trim()
    .split("\n")
    .filter((line) => line.includes("|"))
    .filter(
      (line) => !/^\s*\|?\s*:?-{1,}:?\s*(\|\s*:?-{1,}:?\s*)+\|?\s*$/.test(line),
    )
    .map((line) =>
      line
        .trim()
        .replace(/^\|/, "")
        .replace(/\|$/, "")
        .split("|")
        .map((cell) => cell.trim()),
    );

const renderMessageBody = (text: string, key: string) => {
  if (isMarkdownTable(text)) {
    const rows = parseMarkdownTableRows(text);
    const [header = [], ...bodyRows] = rows;

    return (
      <table className="text-sm" key={key}>
        <thead>
          <tr>
            {header.map((cell) => (
              <th key={`${key}-h-${cell}`}>{cell}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {bodyRows.map((row, rowIndex) => (
            <tr key={`${key}-r-${rowIndex}`}>
              {row.map((cell, cellIndex) => (
                <td key={`${key}-r-${rowIndex}-c-${cellIndex}`}>{cell}</td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    );
  }

  return (
    <p className="break-words text-sm" key={key}>
      {text}
    </p>
  );
};

const getContentBlockLabels = (block: Record<string, unknown>) => {
  const labels: string[] = [];

  if (typeof block.title === "string") {
    labels.push(block.title);
  }

  if (Array.isArray(block.contents)) {
    for (const content of block.contents) {
      if (content && typeof content === "object" && !Array.isArray(content)) {
        const name = (content as Record<string, unknown>).name;
        if (typeof name === "string") {
          labels.push(name);
        }
      }
    }
  }

  return labels;
};

export function ConversationMessage({
  message,
  currentUserName,
  runAgentName,
  className,
}: ConversationMessageProps) {
  const body = getConversationMessageBody(message);
  const displayName = resolveConversationDisplayName({
    message,
    currentUserName,
    runAgentName,
  });
  const compatibleContentBlockTitles = message.contentBlocks.flatMap(
    getContentBlockLabels,
  );
  const showStreamingWaitingState =
    message.streaming === true &&
    message.role === "assistant" &&
    body.length === 0;

  return (
    <article
      className={cn("flex items-start gap-3", className)}
      data-testid="workspace-message"
    >
      <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-muted text-[11px] font-semibold text-muted-foreground">
        {getAvatarInitials(message, displayName)}
      </div>
      <div className="min-w-0 flex-1">
        <ConversationMessageHeader
          currentUserName={currentUserName}
          message={message}
          runAgentName={runAgentName}
        />
        <div
          className={cn(
            "mt-1 space-y-2 rounded-lg",
            message.error &&
              "border border-destructive/30 bg-destructive/10 p-3",
          )}
        >
          {compatibleContentBlockTitles.map((title) => (
            <p
              className="break-words text-sm"
              key={`${message.id}-block-${title}`}
            >
              {title}
            </p>
          ))}
          {body.length ? (
            body.map((text, index) =>
              renderMessageBody(text, `${message.id}-body-${index}`),
            )
          ) : showStreamingWaitingState ? (
            <p
              className="inline-flex items-center gap-2 text-sm italic text-muted-foreground"
              data-testid="workspace-message-streaming-waiting"
            >
              <span
                aria-hidden="true"
                className="h-1.5 w-1.5 animate-pulse rounded-full bg-muted-foreground"
              />
              Waiting for response…
            </p>
          ) : null}
        </div>
        <ConversationFileList files={message.files} messageId={message.id} />
      </div>
    </article>
  );
}
