import { ContentBlockDisplay } from "@/components/core/chatComponents/ContentBlockDisplay";
import { SanitizedMarkdown } from "@/components/core/sanitizedMarkdown";
import { getConversationMessageBody } from "../utils/normalizeConversationMessage";
import { resolveConversationDisplayName } from "../utils/resolveConversationDisplayName";
import type { ContentBlock } from "@/types/chat";
import { cn } from "@/utils/utils";
import type { ConversationMessage as ConversationMessageType } from "../contracts/conversationTypes";
import { ConversationFileList } from "./ConversationFileList";
import { ConversationMessageHeader } from "./ConversationMessageHeader";

export type ConversationMessageProps = {
  message: ConversationMessageType;
  currentUserName?: string | null;
  runAgentName?: string | null;
  className?: string;
};

const getAvatarInitials = (displayName: string) => {
  const initials = displayName
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part.at(0)?.toUpperCase())
    .join("");

  return initials || "?";
};

const isCompatibleContentBlock = (block: unknown): block is ContentBlock => {
  if (!block || typeof block !== "object" || Array.isArray(block)) {
    return false;
  }

  const candidate = block as Record<string, unknown>;

  return (
    typeof candidate.title === "string" &&
    Array.isArray(candidate.contents) &&
    typeof candidate.allow_markdown === "boolean" &&
    typeof candidate.component === "string"
  );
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
  const compatibleBlocks = message.contentBlocks.filter(
    isCompatibleContentBlock,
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
        {getAvatarInitials(displayName)}
      </div>
      <div className="min-w-0 flex-1">
        <ConversationMessageHeader
          currentUserName={currentUserName}
          message={message}
          runAgentName={runAgentName}
        />
        {compatibleBlocks.length ? (
          <ContentBlockDisplay
            chatId={message.id}
            contentBlocks={compatibleBlocks}
            hideHeader={compatibleBlocks.length === 1}
            isLoading={message.streaming}
            state={String(message.properties?.state ?? "")}
          />
        ) : null}
        <div
          className={cn(
            "mt-1 space-y-2 rounded-lg",
            message.error &&
              "border border-destructive/30 bg-destructive/10 p-3",
          )}
        >
          {body.length ? (
            body.map((text, index) => (
              <SanitizedMarkdown
                chatMessage={text}
                className="break-words text-sm"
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
        </div>
        <ConversationFileList files={message.files} messageId={message.id} />
      </div>
    </article>
  );
}
