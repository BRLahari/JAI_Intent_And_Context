import { ContentBlockDisplay } from "@/components/core/chatComponents/ContentBlockDisplay";
import { SanitizedMarkdown } from "@/components/core/sanitizedMarkdown";
import type { ContentBlock } from "@/types/chat";
import { cn } from "@/utils/utils";
import type { ConversationMessage as ConversationMessageType } from "../contracts/conversationTypes";
import { getConversationMessageBody } from "../utils/normalizeConversationMessage";
import { resolveConversationDisplayName } from "../utils/resolveConversationDisplayName";
import { ConversationFileList } from "./ConversationFileList";
import { ConversationMessageActions } from "./ConversationMessageActions";
import { ConversationMessageHeader } from "./ConversationMessageHeader";

export type ConversationMessageProps = {
  message: ConversationMessageType;
  currentUserName?: string | null;
  runAgentName?: string | null;
  className?: string;
};

const hasToolContent = (message: ConversationMessageType) =>
  message.contentBlocks.some((block) =>
    Array.isArray(block.contents)
      ? block.contents.some(
          (content) =>
            content &&
            typeof content === "object" &&
            !Array.isArray(content) &&
            "type" in content &&
            (content as Record<string, unknown>).type === "tool_use",
        )
      : false,
  );

const getFallbackBlockText = (message: ConversationMessageType) => {
  if (hasToolContent(message)) {
    return [];
  }

  return message.contentBlocks.flatMap((block, blockIndex) => {
    const rows: string[] = [];
    if (typeof block.title === "string" && block.title.trim()) {
      rows.push(block.title);
    }

    if (Array.isArray(block.contents)) {
      for (const content of block.contents) {
        if (!content || typeof content !== "object" || Array.isArray(content)) {
          continue;
        }

        const record = content as Record<string, unknown>;
        for (const key of ["text", "content", "message", "error"]) {
          const value = record[key];
          if (typeof value === "string" && value.trim()) {
            rows.push(value);
          }
        }
      }
    }

    return rows.length ? rows : [`Content block ${blockIndex + 1}`];
  });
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
  const fallbackBlockText = getFallbackBlockText(message);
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
        <div className="flex items-start justify-between gap-3">
          <ConversationMessageHeader
            currentUserName={currentUserName}
            message={message}
            runAgentName={runAgentName}
          />
          <ConversationMessageActions message={message} />
        </div>
        <div
          className={cn(
            "mt-2 rounded-lg",
            message.error &&
              "border border-destructive/30 bg-destructive/10 p-3",
          )}
        >
          <section
            className="prose prose-sm max-w-none break-words leading-6 text-foreground dark:prose-invert prose-p:my-2 prose-ul:my-2 prose-ol:my-2 prose-li:my-1 prose-table:my-3 prose-table:text-sm prose-th:border prose-th:border-border prose-th:px-2 prose-th:py-1 prose-td:border prose-td:border-border prose-td:px-2 prose-td:py-1 prose-pre:my-3 prose-pre:overflow-x-auto prose-code:break-words [&_table]:block [&_table]:overflow-x-auto"
            data-testid="workspace-message-body"
          >
            {message.role === "assistant" && message.contentBlocks.length > 0 ? (
              <ContentBlockDisplay
                chatId={message.id}
                contentBlocks={message.contentBlocks as ContentBlock[]}
                hideHeader={true}
                isLoading={message.streaming}
                state={message.streaming ? "partial" : undefined}
              />
            ) : null}
            {fallbackBlockText.map((text, index) => (
              <SanitizedMarkdown
                chatMessage={text}
                className="break-words"
                emptyMessage=""
                isEmpty={false}
                key={`${message.id}-fallback-block-${index}`}
              />
            ))}
            {body.length ? (
              body.map((text, index) => (
                <SanitizedMarkdown
                  chatMessage={text}
                  className="break-words"
                  emptyMessage=""
                  isEmpty={false}
                  key={`${message.id}-body-${index}`}
                />
              ))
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
          </section>
        </div>
        <ConversationFileList
          className="mt-3 flex flex-wrap gap-2"
          files={message.files}
          messageId={message.id}
        />
        {message.role !== "assistant" && message.contentBlocks.length > 0 ? (
          <ContentBlockDisplay
            chatId={message.id}
            contentBlocks={message.contentBlocks as ContentBlock[]}
            hideHeader={true}
            isLoading={message.streaming}
            state={message.streaming ? "partial" : undefined}
          />
        ) : null}
      </div>
    </article>
  );
}
