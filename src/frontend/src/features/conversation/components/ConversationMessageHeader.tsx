import type { ConversationMessage } from "../contracts/conversationTypes";
import { formatConversationTimestamp } from "../utils/normalizeConversationMessage";
import { resolveConversationDisplayName } from "../utils/resolveConversationDisplayName";

import { ConversationResponseMetrics } from "./ConversationResponseMetrics";

export type ConversationMessageHeaderProps = {
  message: ConversationMessage;
  currentUserName?: string | null;
  runAgentName?: string | null;
};

export function ConversationMessageHeader({
  message,
  currentUserName,
  runAgentName,
}: ConversationMessageHeaderProps) {
  const displayName = resolveConversationDisplayName({
    message,
    currentUserName,
    runAgentName,
  });
  const displayTimestamp = formatConversationTimestamp(message.timestamp);

  return (
    <div className="flex min-h-8 w-full flex-wrap items-center gap-x-3 gap-y-2 pr-16 text-xs">
      <span className="text-sm font-semibold tracking-tight text-foreground">
        {displayName}
      </span>
      {message.category && message.category !== "message" ? (
        <span className="rounded-full border border-border bg-muted/40 px-2 py-0.5 text-[10px] uppercase tracking-[0.08em] text-muted-foreground">
          {message.category}
        </span>
      ) : null}
      {message.error ? (
        <span className="rounded-full border border-destructive/30 bg-destructive/10 px-2 py-0.5 text-[10px] uppercase tracking-[0.08em] text-destructive">
          Error
        </span>
      ) : null}
      {message.streaming ? (
        <span
          className="inline-flex items-center gap-1 rounded-full border border-primary/20 bg-primary/10 px-2 py-0.5 text-[10px] uppercase tracking-[0.08em] text-primary"
          data-testid="workspace-message-streaming"
        >
          <span
            aria-hidden="true"
            className="h-1.5 w-1.5 animate-pulse rounded-full bg-primary"
          />
          Streaming…
        </span>
      ) : null}
      {displayTimestamp ? (
        <>
          <time
            dateTime={message.timestamp}
            className="text-[11px] tabular-nums text-muted-foreground/80"
          >
            {displayTimestamp}
          </time>
          {(() => {
            const hour = Number(displayTimestamp.slice(11, 13));
            return Number.isFinite(hour) ? (
              <span className="-ml-2 text-[11px] text-muted-foreground/80">
                {hour >= 12 ? "PM" : "AM"}
              </span>
            ) : null;
          })()}
        </>
      ) : null}
      <ConversationResponseMetrics message={message} />
    </div>
  );
}
