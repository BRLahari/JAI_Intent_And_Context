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

const isRecord = (value: unknown): value is Record<string, unknown> =>
  Boolean(value) && typeof value === "object" && !Array.isArray(value);

const readTextValue = (record: Record<string, unknown>, key: string) => {
  const value = record[key];

  if (typeof value === "string" && value.trim()) {
    return value;
  }

  return undefined;
};

const normalizeToolContentBlock = (
  block: ConversationMessageType["contentBlocks"][number],
): ContentBlock | undefined => {
  if (!isRecord(block) || !Array.isArray(block.contents)) {
    return undefined;
  }

  const contents = block.contents
    .filter(isRecord)
    .filter((content) => content.type === "tool_use")
    .map((content) => ({
      ...content,
      tool_input: isRecord(content.tool_input) ? content.tool_input : {},
    }));

  if (contents.length === 0) {
    return undefined;
  }

  return {
    title: readTextValue(block, "title") ?? "Agent Steps",
    component: readTextValue(block, "component") ?? "agent",
    allow_markdown:
      typeof block.allow_markdown === "boolean" ? block.allow_markdown : true,
    contents: contents as ContentBlock["contents"],
    ...(Array.isArray(block.media_url) ? { media_url: block.media_url } : {}),
  };
};

const STRUCTURAL_BLOCK_TITLES = new Set(["agent steps"]);

const isStructuralBlockTitle = (value: unknown) =>
  typeof value === "string" &&
  STRUCTURAL_BLOCK_TITLES.has(
    value.trim().toLowerCase().replace(/[\s_-]+/g, " "),
  );

const RENDERABLE_LEGACY_BLOCK_TYPES = new Set([
  "markdown",
  "plain text",
  "plaintext",
  "text",
]);

const normalizeBlockType = (value: unknown) =>
  typeof value === "string"
    ? value.trim().toLowerCase().replace(/[\s_-]+/g, " ")
    : undefined;

const isRenderableLegacyTextBlock = (block: Record<string, unknown>) => {
  const blockType = normalizeBlockType(block.type);

  return blockType ? RENDERABLE_LEGACY_BLOCK_TYPES.has(blockType) : false;
};

const getToolContentBlocks = (message: ConversationMessageType) =>
  message.contentBlocks
    .map(normalizeToolContentBlock)
    .filter((block): block is ContentBlock => block !== undefined);

const getFallbackBlockText = (message: ConversationMessageType) =>
  message.contentBlocks.flatMap((block, blockIndex) => {
    if (!isRecord(block)) {
      return [];
    }

    if (normalizeToolContentBlock(block)) {
      return [];
    }

    if (isRenderableLegacyTextBlock(block)) {
      return [];
    }

    const isStructuralBlock = isStructuralBlockTitle(block.title);

    if (isStructuralBlock) {
      return [];
    }

    const rows = [readTextValue(block, "title")].filter(
      (value): value is string => value !== undefined,
    );

    rows.push(
      ...[
        readTextValue(block, "text"),
        readTextValue(block, "content"),
        readTextValue(block, "message"),
        readTextValue(block, "error"),
      ].filter((value): value is string => value !== undefined),
    );

    if (Array.isArray(block.contents)) {
      for (const content of block.contents) {
        if (!isRecord(content) || content.type === "tool_use") {
          continue;
        }

        rows.push(
          ...[
            readTextValue(content, "text"),
            readTextValue(content, "content"),
            readTextValue(content, "message"),
            readTextValue(content, "error"),
          ].filter((value): value is string => value !== undefined),
        );
      }
    }

    return rows.length ? rows : [`Content block ${blockIndex + 1}`];
  });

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
  const toolContentBlocks = getToolContentBlocks(message);
  const fallbackBlockText = getFallbackBlockText(message);
  const showStreamingWaitingState =
    message.streaming === true &&
    message.role === "assistant" &&
    body.length === 0;

  return (
    <article
      className={cn("group relative flex items-start gap-3", className)}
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
        </div>
        <div
          className={cn(
            "absolute right-0 top-0 z-10",
            "opacity-0 transition-opacity",
            "group-hover:opacity-100 group-focus-within:opacity-100 focus-within:opacity-100",
          )}
          data-testid="conversation-message-actions"
        >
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
            {message.role === "assistant" && toolContentBlocks.length > 0 ? (
              <ContentBlockDisplay
                chatId={message.id}
                contentBlocks={toolContentBlocks}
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
        {message.role !== "assistant" && toolContentBlocks.length > 0 ? (
          <ContentBlockDisplay
            chatId={message.id}
            contentBlocks={toolContentBlocks}
            hideHeader={true}
            isLoading={message.streaming}
            state={message.streaming ? "partial" : undefined}
          />
        ) : null}
      </div>
    </article>
  );
}
