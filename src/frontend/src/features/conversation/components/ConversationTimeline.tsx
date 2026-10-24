
import { cn } from "@/utils/utils";

import type { ConversationMessage } from "../contracts/conversationTypes";
import { requestsSql } from "../utils/conversationSql";
import { deduplicateConversationMessages } from "../utils/deduplicateConversationMessages";
import { isRenderableConversationMessage } from "../utils/normalizeConversationMessage";
import { ConversationEmptyState } from "./ConversationEmptyState";
import { ConversationMessage as ConversationMessageArticle } from "./ConversationMessage";

export type ConversationTimelineTheme = {
  className?: string;
  centeredColumnClassName?: string;
  messageClassName?: string;
};

export type ConversationTimelineProps = {
  messages: ConversationMessage[];
  isLoading?: boolean;
  error?: Error | null;
  emptyTitle?: string;
  emptyDescription?: string;
  fallback?: React.ReactNode;
  currentUserName?: string | null;
  runAgentName?: string | null;
  onRetry?: () => void;
  className?: string;
  theme?: ConversationTimelineTheme;
};

export function ConversationTimeline({
  messages,
  isLoading = false,
  error,
  emptyTitle,
  emptyDescription,
  fallback,
  currentUserName,
  runAgentName,
  onRetry,
  className,
  theme,
}: ConversationTimelineProps) {
  const renderableMessages = deduplicateConversationMessages(messages).filter(
    isRenderableConversationMessage,
  );

  let sqlRequested = false;

  const sqlRequests = new Map<string, boolean>();

  for (const message of messages) {
    if (message.role === "user") {
      sqlRequested = requestsSql(message);
    }

    sqlRequests.set(message.id, sqlRequested);
  }

  if (isLoading) {
    return <ConversationEmptyState state="loading" />;
  }

  if (error) {
    return (
      <ConversationEmptyState
        errorMessage={error.message}
        onRetry={onRetry}
        state="error"
      />
    );
  }

  if (!renderableMessages.length) {
    return fallback ? (
      <div
        className={cn(
          "mx-auto flex w-full max-w-3xl flex-col gap-4 px-6 py-8",
          theme?.centeredColumnClassName,
        )}
        data-testid="conversation-centered-column"
      >
        {fallback}
      </div>
    ) : (
      <ConversationEmptyState
        description={emptyDescription}
        title={emptyTitle}
      />
    );
  }

  return (
    <div
      className={cn(
        "h-full overflow-y-auto",
        theme?.className,
        className,
      )}
    >
      <div
        className={cn(
          "flex w-full flex-col gap-6 px-6 py-8",
          theme?.centeredColumnClassName,
        )}
        data-testid="conversation-centered-column"
      >
        {renderableMessages.map((message) => (
          <ConversationMessageArticle
            key={message.id}
            className={theme?.messageClassName}
            currentUserName={currentUserName}
            message={message}
            runAgentName={runAgentName}
            showSql={sqlRequests.get(message.id)}
          />
        ))}
      </div>
    </div>
  );
}
