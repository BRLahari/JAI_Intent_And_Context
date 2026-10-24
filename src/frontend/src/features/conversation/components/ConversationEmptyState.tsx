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
    title: "How can I help?",
    description: "Ask JAI a question about your business or data.",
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
        "mx-auto flex min-h-[240px] max-w-lg flex-col items-center justify-center px-6 py-12 text-center"
      }
      data-testid={
        state === "loading"
          ? "workspace-messages-loading"
          : state === "error"
            ? "workspace-messages-error"
            : "conversation-empty-state"
      }
    >
      <p className="text-xl font-medium tracking-tight text-foreground">
        {title ?? copy.title}
      </p>
      <p className="mt-3 text-sm leading-6 text-muted-foreground">
        {description ?? copy.description}
      </p>
      {errorMessage ? (
        <p className="mt-3 text-sm leading-6 text-muted-foreground">
          {errorMessage}
        </p>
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
