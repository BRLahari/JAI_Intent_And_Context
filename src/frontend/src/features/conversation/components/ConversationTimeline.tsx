import { deduplicateConversationMessages } from "../utils/deduplicateConversationMessages";
import { cn } from "@/utils/utils";
import type { ConversationMessage } from "../contracts/conversationTypes";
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
    <div className={cn("h-full overflow-y-auto", theme?.className, className)}>
      <div
        className={cn(
          "mx-auto flex w-full max-w-3xl flex-col gap-6 px-6 py-8",
          theme?.centeredColumnClassName,
        )}
        data-testid="conversation-centered-column"
      >
        {renderableMessages.map((message) => (
          <ConversationMessageArticle
            className={theme?.messageClassName}
            currentUserName={currentUserName}
            key={message.id}
            message={message}
            runAgentName={runAgentName}
          />
        ))}
      </div>
    </div>
  );
}
