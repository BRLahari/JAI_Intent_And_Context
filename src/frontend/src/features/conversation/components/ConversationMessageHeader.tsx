import MessageMetadata from "@/components/common/messageMetadataComponent";
import type { ConversationMessage } from "../contracts/conversationTypes";
import { formatConversationTimestamp } from "../utils/normalizeConversationMessage";
import { resolveConversationDisplayName } from "../utils/resolveConversationDisplayName";

type Usage = {
  total_tokens?: number | null;
  input_tokens?: number | null;
  output_tokens?: number | null;
};

export type ConversationMessageHeaderProps = {
  message: ConversationMessage;
  currentUserName?: string | null;
  runAgentName?: string | null;
};

function readNumber(value: unknown) {
  return typeof value === "number" && Number.isFinite(value)
    ? value
    : undefined;
}

function readUsage(value: unknown): Usage | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return undefined;
  }

  const usage = value as Usage;
  return usage.total_tokens != null ||
    usage.input_tokens != null ||
    usage.output_tokens != null
    ? usage
    : undefined;
}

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
  const duration =
    readNumber(message.properties?.build_duration) ??
    readNumber(message.properties?.duration);
  const usage = readUsage(message.properties?.usage);
  const displayTimestamp = formatConversationTimestamp(message.timestamp);

  return (
    <div className="flex flex-wrap items-center gap-2 text-xs">
      <span className="font-medium text-foreground">{displayName}</span>
      {message.category ? (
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
          <span className="text-muted-foreground">{displayTimestamp}</span>
          {(() => {
            const hour = Number(displayTimestamp.slice(11, 13));
            return Number.isFinite(hour) ? (
              <span className="text-muted-foreground">
                {hour >= 12 ? "PM" : "AM"}
              </span>
            ) : null;
          })()}
        </>
      ) : null}
      <MessageMetadata
        duration={duration}
        usage={usage}
        timestamp={message.timestamp}
        subtle
      />
    </div>
  );
}
