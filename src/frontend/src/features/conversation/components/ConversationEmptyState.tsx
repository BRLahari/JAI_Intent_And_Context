export type ConversationEmptyStateProps = {
  title?: string;
  description?: string;
  state?: "empty" | "loading" | "error";
  className?: string;
  onRetry?: () => void;
  errorMessage?: string;
};

const DEFAULT_COPY = {
  empty: {
    title: "Conversation",
    description: "Start the conversation to see messages here.",
  },
  loading: {
    title: "Loading conversation",
    description: "Loading conversation messages…",
  },
  error: {
    title: "Conversation unavailable",
    description: "Could not load conversation messages.",
  },
};

export function ConversationEmptyState({
  title,
  description,
  state = "empty",
  className,
  onRetry,
  errorMessage,
}: ConversationEmptyStateProps) {
  const copy = DEFAULT_COPY[state];

  return (
    <div
      className={
        className ??
        "rounded-2xl border border-border bg-card px-6 py-8 text-center shadow-sm"
      }
      data-testid={
        state === "loading"
          ? "workspace-messages-loading"
          : state === "error"
            ? "workspace-messages-error"
            : "conversation-empty-state"
      }
    >
      <p className="text-[11px] font-semibold uppercase tracking-[0.12em] text-muted-foreground">
        {title ?? copy.title}
      </p>
      <p className="mt-2 text-sm text-muted-foreground">
        {description ?? copy.description}
      </p>
      {errorMessage ? (
        <p className="mt-2 text-sm text-muted-foreground">{errorMessage}</p>
      ) : null}
      {onRetry ? (
        <button
          className="mt-4 rounded-md border border-border px-3 py-1.5 text-sm font-medium text-foreground hover:bg-muted"
          onClick={onRetry}
          type="button"
        >
          Retry
        </button>
      ) : null}
    </div>
  );
}
