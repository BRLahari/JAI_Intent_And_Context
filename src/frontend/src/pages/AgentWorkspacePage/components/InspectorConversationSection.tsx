import Markdown, { type Components } from "react-markdown";
import rehypeSanitize from "rehype-sanitize";
import remarkGfm from "remark-gfm";
import type { WorkspaceTheme } from "../theme";
import type {
  InspectorConversationMessage,
  InspectorConversationStatus,
  InspectorQuerySection,
  InspectorSessionState,
  NormalizedInspectorConversation,
} from "../types";
import {
  InspectorSectionEmpty,
  InspectorSectionError,
  InspectorSectionSkeleton,
} from "./InspectorSectionState";

const CLIENT_SAFE_ERROR_MESSAGE =
  "Unable to load conversation history. Please try again.";

const TRANSCRIPT_SANITIZE_SCHEMA = {
  tagNames: [
    "a",
    "blockquote",
    "br",
    "code",
    "del",
    "em",
    "h1",
    "h2",
    "h3",
    "h4",
    "h5",
    "h6",
    "li",
    "ol",
    "p",
    "pre",
    "s",
    "span",
    "strong",
    "ul",
  ],
  attributes: {
    a: ["href", "target", "rel"],
    code: ["className"],
  },
  protocols: {
    href: ["http", "https"],
  },
};

const toClientSafeHref = (value: string) => {
  try {
    const url = new URL(value);

    return url.protocol === "http:" || url.protocol === "https:"
      ? value
      : undefined;
  } catch {
    return undefined;
  }
};

const formatLocalTime = (timestamp: string) =>
  new Intl.DateTimeFormat(undefined, {
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(timestamp));

const formatDateSeparator = (timestamp: string) =>
  new Intl.DateTimeFormat(undefined, {
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(new Date(timestamp));

const getDateKey = (timestamp?: string) =>
  timestamp ? new Date(timestamp).toISOString().slice(0, 10) : undefined;

const getRoleColor = (
  role: InspectorConversationMessage["role"],
  theme: WorkspaceTheme,
) => (role === "user" ? theme.primary : theme.avatarBg);

const statusLabel: Record<InspectorConversationStatus, string | null> = {
  complete: null,
  failed: "Failed",
  streaming: "Streaming",
};

function TranscriptStatusBadge({
  status,
  theme,
}: {
  status: InspectorConversationStatus;
  theme: WorkspaceTheme;
}) {
  const label = statusLabel[status];

  if (!label) {
    return null;
  }

  const isFailed = status === "failed";

  return (
    <span
      className={`rounded-full border px-2 py-0.5 text-[10px] font-semibold uppercase ${
        status === "streaming" ? "animate-pulse" : ""
      }`}
      style={{
        backgroundColor: isFailed ? theme.surfaceError : theme.surfaceBlue,
        borderColor: isFailed
          ? theme.surfaceErrorBorder
          : theme.surfaceBlueBorder,
        color: isFailed ? theme.error : theme.traceBlue,
      }}
    >
      {label}
    </span>
  );
}

function TranscriptDateSeparator({
  label,
  theme,
}: {
  label: string;
  theme: WorkspaceTheme;
}) {
  return (
    <div className="flex items-center gap-3 px-0 py-2">
      <div
        className="h-px flex-1"
        style={{ backgroundColor: theme.panelBorder }}
      />
      <div
        className="shrink-0 text-[10px] font-semibold uppercase tracking-[0.10em]"
        style={{ color: theme.textMuted }}
      >
        {label}
      </div>
      <div
        className="h-px flex-1"
        style={{ backgroundColor: theme.panelBorder }}
      />
    </div>
  );
}

function TranscriptMarkdown({
  content,
  theme,
}: {
  content: string;
  theme: WorkspaceTheme;
}) {
  const components: Components = {
    a({ children, href }) {
      if (!href) {
        return <span>{children}</span>;
      }

      return (
        <a
          href={href}
          rel="noopener noreferrer"
          target="_blank"
          style={{ color: theme.primary }}
        >
          {children}
        </a>
      );
    },
    blockquote({ children }) {
      return (
        <blockquote
          className="my-2 border-l-2 pl-3"
          style={{ borderColor: theme.panelBorder, color: theme.textSecondary }}
        >
          {children}
        </blockquote>
      );
    },
    code({ children, className }) {
      const language = /language-([a-z0-9_-]+)/i.exec(className ?? "")?.[1];

      return (
        <span className="block min-w-0">
          {language ? (
            <span
              className="mb-1 block text-[10px] font-semibold uppercase tracking-wide"
              style={{ color: theme.textMuted }}
            >
              {language}
            </span>
          ) : null}
          <pre
            className="my-2 overflow-x-auto rounded-md p-3 text-[11px] leading-[1.6]"
            style={{
              backgroundColor: theme.surfaceMuted,
              border: `1px solid ${theme.panelBorder}`,
            }}
          >
            <code>{children}</code>
          </pre>
        </span>
      );
    },
    img({ alt }) {
      return <span>{alt ?? ""}</span>;
    },
    li({ children }) {
      return <li className="my-0.5">{children}</li>;
    },
    ol({ children }) {
      return <ol className="my-1 list-decimal pl-5">{children}</ol>;
    },
    p({ children }) {
      return <p className="my-1 first:mt-0 last:mb-0">{children}</p>;
    },
    pre({ children }) {
      return <>{children}</>;
    },
    ul({ children }) {
      return <ul className="my-1 list-disc pl-5">{children}</ul>;
    },
  };

  return (
    <Markdown
      components={components}
      rehypePlugins={[[rehypeSanitize, TRANSCRIPT_SANITIZE_SCHEMA]]}
      remarkPlugins={[remarkGfm]}
      skipHtml
      urlTransform={(url) => toClientSafeHref(url) ?? ""}
    >
      {content}
    </Markdown>
  );
}

function FilenameChips({
  names,
  theme,
}: {
  names: string[];
  theme: WorkspaceTheme;
}) {
  if (names.length === 0) {
    return null;
  }

  return (
    <div className="mt-1.5 flex flex-row flex-wrap gap-1.5">
      {names.map((name, index) => (
        <span
          className="inline-flex max-w-[160px] items-center gap-1 truncate rounded border px-2 py-0.5 text-[11px]"
          key={`${index}-${name}`}
          style={{
            backgroundColor: theme.pillBg,
            borderColor: theme.pillBorder,
            color: theme.textSecondary,
          }}
        >
          <span aria-hidden="true">file</span>
          <span className="truncate">{name}</span>
        </span>
      ))}
    </div>
  );
}

function TranscriptRow({
  message,
  theme,
}: {
  message: InspectorConversationMessage;
  theme: WorkspaceTheme;
}) {
  const roleColor = getRoleColor(message.role, theme);

  return (
    <article className="flex flex-row items-stretch gap-0 py-3">
      <div
        aria-hidden="true"
        className="w-0.5 shrink-0 rounded-none"
        style={{ backgroundColor: roleColor }}
      />
      <div className="flex min-w-0 flex-1 flex-col gap-1.5 pl-3">
        <div className="flex flex-row flex-wrap items-center gap-2">
          <span
            className="text-[11px] font-semibold"
            style={{ color: roleColor }}
          >
            {message.senderLabel}
          </span>
          {message.timestamp ? (
            <time
              className="shrink-0 text-[11px]"
              dateTime={message.timestamp}
              style={{ color: theme.textTertiary }}
            >
              {formatLocalTime(message.timestamp)}
            </time>
          ) : null}
          <TranscriptStatusBadge status={message.status} theme={theme} />
        </div>
        <div
          className="min-w-0 text-[13px] leading-[1.55]"
          style={{ color: theme.textPrimary }}
        >
          {message.body.map((content, index) => (
            <TranscriptMarkdown
              content={content}
              key={`${index}-${content.slice(0, 24)}`}
              theme={theme}
            />
          ))}
        </div>
        <FilenameChips names={message.attachmentNames} theme={theme} />
      </div>
    </article>
  );
}

function TranscriptList({
  messages,
  theme,
}: {
  messages: InspectorConversationMessage[];
  theme: WorkspaceTheme;
}) {
  let previousDateKey: string | undefined;

  return (
    <section
      aria-label="Selected conversation transcript"
      className="space-y-0 text-xs"
      role="log"
      style={{ color: theme.textPrimary }}
    >
      {messages.map((message, index) => {
        const dateKey = getDateKey(message.timestamp);
        const shouldShowDate =
          dateKey !== undefined && dateKey !== previousDateKey;
        previousDateKey = dateKey ?? previousDateKey;

        return (
          <div
            key={`${index}-${message.role}-${message.timestamp ?? "untimed"}`}
          >
            {shouldShowDate && message.timestamp ? (
              <TranscriptDateSeparator
                label={formatDateSeparator(message.timestamp)}
                theme={theme}
              />
            ) : null}
            <TranscriptRow message={message} theme={theme} />
          </div>
        );
      })}
    </section>
  );
}

export function InspectorConversationSection({
  section,
  sessionState,
  theme,
}: {
  section: InspectorQuerySection<NormalizedInspectorConversation>;
  sessionState?: InspectorSessionState;
  theme: WorkspaceTheme;
}) {
  if (sessionState === "none") {
    return (
      <InspectorSectionEmpty
        title="No session selected"
        message="Select a conversation from the sidebar to review its history."
        theme={theme}
      />
    );
  }

  if (section.isLoading) {
    return <InspectorSectionSkeleton title="Conversation" theme={theme} />;
  }

  if (section.error) {
    return (
      <InspectorSectionError
        title="Conversation"
        error={CLIENT_SAFE_ERROR_MESSAGE}
        onRetry={section.onRetry}
        theme={theme}
      />
    );
  }

  if (!section.data) {
    return (
      <InspectorSectionEmpty
        title="Conversation unavailable"
        message="This conversation is no longer accessible."
        theme={theme}
      />
    );
  }

  if (section.data.messages.length === 0) {
    return (
      <InspectorSectionEmpty
        title="Conversation"
        message="No messages in this conversation yet."
        theme={theme}
      />
    );
  }

  return (
    <section className="space-y-3 text-xs">
      <article
        className="rounded-lg border p-4"
        style={{
          backgroundColor: theme.surface,
          borderColor: theme.panelBorder,
          boxShadow: theme.shadowSoft,
        }}
      >
        <div className="mb-2">
          <h3
            className="text-[13px] font-semibold"
            style={{ color: theme.textPrimary }}
          >
            Conversation
          </h3>
          <p className="mt-1 text-[11px]" style={{ color: theme.textTertiary }}>
            Read-only history for the selected session.
          </p>
        </div>
        <TranscriptList messages={section.data.messages} theme={theme} />
      </article>
    </section>
  );
}
