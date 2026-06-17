import { SanitizedMarkdown } from "@/components/core/sanitizedMarkdown";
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
            "mt-2 rounded-lg",
            message.error &&
              "border border-destructive/30 bg-destructive/10 p-3",
          )}
        >
          <section
            className="prose prose-sm max-w-none break-words leading-6 text-foreground dark:prose-invert prose-p:my-2 prose-ul:my-2 prose-ol:my-2 prose-li:my-1 prose-table:my-3 prose-table:text-sm prose-th:border prose-th:border-border prose-th:px-2 prose-th:py-1 prose-td:border prose-td:border-border prose-td:px-2 prose-td:py-1 prose-pre:my-3 prose-pre:overflow-x-auto prose-code:break-words [&_table]:block [&_table]:overflow-x-auto"
            data-testid="workspace-message-body"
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
      </div>
    </article>
  );
}
