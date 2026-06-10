import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace/use-get-run-messages";

import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun } from "../types";
import { StepListCard } from "./StepListCard";
import { ToolChoiceCard } from "./ToolChoiceCard";

type ConversationThreadProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  messages: WorkspaceRunMessageRead[];
  isLoadingMessages?: boolean;
  messagesError?: Error | null;
  onRetryMessages?: () => void;
};

type MessageRole = "user" | "assistant" | "tool" | "unknown";

const RENDERABLE_CONVERSATION_BLOCK_TYPES = new Set([
  "markdown",
  "plain text",
  "plaintext",
  "text",
]);

const NON_RENDERABLE_MESSAGE_CATEGORIES = new Set([
  "tool",
  "status",
  "debug",
  "trace",
]);

const NON_RENDERABLE_MESSAGE_ROLES = new Set([
  "tool",
  "status",
  "debug",
  "trace",
]);

const CONTROL_PAYLOAD_KEYS = [
  "title",
  "contents",
  "tool",
  "trace",
  "payload",
  "event",
  "data",
  "steps",
  "status",
  "properties",
] as const;

const CONVERSATION_TEXT_BLOCK_FIELDS = ["text", "content", "message"] as const;

const roleLabels: Record<MessageRole, string> = {
  user: "User",
  assistant: "Assistant",
  tool: "Tool",
  unknown: "Message",
};

function normalizeRole(message: WorkspaceRunMessageRead): MessageRole {
  const roleCandidates = [message.actor, message.sender, message.senderName]
    .filter(Boolean)
    .map((role) => role?.toLowerCase() ?? "");

  if (
    roleCandidates.some(
      (role) => role.includes("user") || role.includes("human"),
    )
  ) {
    return "user";
  }

  if (
    roleCandidates.some(
      (role) =>
        role.includes("assistant") ||
        role.includes("agent") ||
        role.includes("ai"),
    )
  ) {
    return "assistant";
  }

  if (roleCandidates.some((role) => role.includes("tool"))) {
    return "tool";
  }

  return "unknown";
}

function getRoleInitial(role: MessageRole) {
  if (role === "user") {
    return "PM";
  }

  if (role === "assistant") {
    return "AI";
  }

  if (role === "tool") {
    return "TL";
  }

  return "?";
}

function getMessageDisplayName(
  message: WorkspaceRunMessageRead,
  role: MessageRole,
  run: AgentWorkspaceRun,
) {
  if (role === "user") {
    return roleLabels.user;
  }

  if (message.senderName) {
    return message.senderName;
  }

  if (role === "assistant") {
    return run.agentName;
  }

  return roleLabels[role];
}

function normalizeConversationBlockType(blockType: string) {
  return blockType
    .trim()
    .toLowerCase()
    .replace(/[\s_-]+/g, " ");
}

function normalizeConversationControlValue(value?: string | null) {
  return (
    value
      ?.trim()
      .replace(/[\s_-]+/g, " ")
      .toLowerCase() ?? ""
  );
}

function isJsonObjectOrArrayString(value: string) {
  try {
    const parsedValue = JSON.parse(value);

    return typeof parsedValue === "object" && parsedValue !== null;
  } catch {
    return false;
  }
}

function isJsonLikeString(value: string) {
  return (
    (value.startsWith("{") && value.includes("}")) ||
    (value.startsWith("[") && value.includes("]"))
  );
}

function hasControlPayloadKey(value: string) {
  return CONTROL_PAYLOAD_KEYS.some((key) =>
    new RegExp(`(?:["']?${key}["']?\\s*:)`, "i").test(value),
  );
}

function getSafeConversationText(value: string) {
  const trimmedValue = value.trim();

  if (!trimmedValue) {
    return undefined;
  }

  if (isJsonObjectOrArrayString(trimmedValue)) {
    return undefined;
  }

  if (isJsonLikeString(trimmedValue) && hasControlPayloadKey(trimmedValue)) {
    return undefined;
  }

  return value;
}

function hasNonRenderableCategory(message: WorkspaceRunMessageRead) {
  return NON_RENDERABLE_MESSAGE_CATEGORIES.has(
    normalizeConversationControlValue(message.category),
  );
}

function hasNonRenderableRole(message: WorkspaceRunMessageRead) {
  return [message.actor, message.sender, message.senderName].some((role) =>
    NON_RENDERABLE_MESSAGE_ROLES.has(normalizeConversationControlValue(role)),
  );
}

function isRenderableConversationBlock(block: Record<string, unknown>) {
  const blockType = block.type;

  return (
    typeof blockType === "string" &&
    RENDERABLE_CONVERSATION_BLOCK_TYPES.has(
      normalizeConversationBlockType(blockType),
    )
  );
}

function getConversationBlockText(block: Record<string, unknown>) {
  if (!isRenderableConversationBlock(block)) {
    return [];
  }

  return CONVERSATION_TEXT_BLOCK_FIELDS.map((field) => {
    const value = block[field];

    return typeof value === "string"
      ? getSafeConversationText(value)
      : undefined;
  }).filter((value): value is string => value !== undefined);
}

function getMessageBody(message: WorkspaceRunMessageRead) {
  const text = getSafeConversationText(message.text);

  if (text) {
    return [text];
  }

  return message.contentBlocks.flatMap(getConversationBlockText);
}

function isRenderableConversationMessage(message: WorkspaceRunMessageRead) {
  if (message.streaming === true && !message.text.trim()) {
    return true;
  }

  if (hasNonRenderableCategory(message) || hasNonRenderableRole(message)) {
    return false;
  }

  return getMessageBody(message).length > 0;
}

function compareMessagesChronologically(
  left: WorkspaceRunMessageRead,
  right: WorkspaceRunMessageRead,
) {
  const leftTime = Date.parse(left.timestamp);
  const rightTime = Date.parse(right.timestamp);

  if (Number.isNaN(leftTime) || Number.isNaN(rightTime)) {
    return left.timestamp.localeCompare(right.timestamp);
  }

  return leftTime - rightTime;
}

function isStructurallyInvalidTimestamp(timestamp: string) {
  const match = timestamp.match(
    /^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(?:Z|[+-]\d{2}:?\d{2})?)?$/,
  );

  if (!match) {
    return false;
  }

  const [, year, month, day, hour = "00", minute = "00", second = "00"] = match;
  const yearValue = Number(year);
  const monthValue = Number(month);
  const dayValue = Number(day);
  const hourValue = Number(hour);
  const minuteValue = Number(minute);
  const secondValue = Number(second);
  const daysInMonth = new Date(yearValue, monthValue, 0).getDate();

  return (
    monthValue < 1 ||
    monthValue > 12 ||
    dayValue < 1 ||
    dayValue > daysInMonth ||
    hourValue > 23 ||
    minuteValue > 59 ||
    secondValue > 59
  );
}

function formatLocalMessageTimestamp(timestamp?: string | null) {
  if (!timestamp) {
    return "—";
  }

  if (isStructurallyInvalidTimestamp(timestamp)) {
    return timestamp;
  }

  const normalized = timestamp.replace(
    /^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2})$/,
    "$1T$2",
  );
  const parsedTimestamp = new Date(normalized);

  if (Number.isNaN(parsedTimestamp.getTime())) {
    return timestamp;
  }

  const pad = (value: number) => String(value).padStart(2, "0");

  return `${parsedTimestamp.getFullYear()}-${pad(
    parsedTimestamp.getMonth() + 1,
  )}-${pad(parsedTimestamp.getDate())} ${pad(parsedTimestamp.getHours())}:${pad(
    parsedTimestamp.getMinutes(),
  )}:${pad(parsedTimestamp.getSeconds())}`;
}

function MessageAvatar({
  role,
  theme,
}: {
  role: MessageRole;
  theme: WorkspaceTheme;
}) {
  const isAssistant = role === "assistant";
  const isTool = role === "tool";

  return (
    <div
      className={`flex h-8 w-8 shrink-0 items-center justify-center text-[11px] font-semibold ${
        isAssistant || isTool ? "rounded-md" : "rounded-full"
      }`}
      style={{
        backgroundColor: isAssistant
          ? theme.surfaceBlue
          : isTool
            ? theme.surfaceMuted
            : theme.avatarBg,
        border:
          isAssistant || isTool
            ? `1px solid ${isAssistant ? theme.surfaceBlueBorder : theme.panelBorder}`
            : undefined,
        color: isAssistant || isTool ? theme.primaryStrong : theme.surface,
      }}
    >
      {getRoleInitial(role)}
    </div>
  );
}

function MessageArticle({
  message,
  run,
  theme,
}: {
  message: WorkspaceRunMessageRead;
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
}) {
  const role = normalizeRole(message);
  const body = getMessageBody(message);
  const isStreaming = message.streaming === true;
  const showStreamingWaitingState =
    isStreaming && role === "assistant" && body.length === 0;

  return (
    <article className="flex items-start gap-3" data-testid="workspace-message">
      <MessageAvatar role={role} theme={theme} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium" style={{ color: theme.textPrimary }}>
            {getMessageDisplayName(message, role, run)}
          </span>
          {message.category ? (
            <span
              className="rounded-full px-2 py-0.5 text-[10px] uppercase tracking-[0.08em]"
              style={{
                backgroundColor: theme.pillBg,
                border: `1px solid ${theme.pillBorder}`,
                color: theme.textSecondary,
              }}
            >
              {message.category}
            </span>
          ) : null}
          {message.error ? (
            <span
              className="rounded-full px-2 py-0.5 text-[10px] uppercase tracking-[0.08em]"
              style={{
                backgroundColor: theme.surfaceError,
                border: `1px solid ${theme.surfaceErrorBorder}`,
                color: theme.error,
              }}
            >
              Error
            </span>
          ) : null}
          {isStreaming ? (
            <span
              className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] uppercase tracking-[0.08em]"
              data-testid="workspace-message-streaming"
              style={{
                backgroundColor: theme.surfaceBlue,
                border: `1px solid ${theme.surfaceBlueBorder}`,
                color: theme.primaryStrong,
              }}
            >
              <span
                aria-hidden="true"
                className="h-1.5 w-1.5 animate-pulse rounded-full"
                style={{ backgroundColor: theme.primaryStrong }}
              />
              Streaming…
            </span>
          ) : null}
          <span style={{ color: theme.textTertiary }}>
            {formatLocalMessageTimestamp(message.timestamp)}
          </span>
        </div>
        <div
          className={`mt-1 space-y-2 rounded-lg ${message.error ? "border p-3" : ""}`}
          style={
            message.error
              ? {
                  backgroundColor: theme.surfaceError,
                  borderColor: theme.surfaceErrorBorder,
                }
              : undefined
          }
        >
          {body.length ? (
            body.map((text, index) => (
              <p
                className="whitespace-pre-wrap break-words text-sm"
                key={`${message.id}-body-${index}`}
                style={{ color: theme.textPrimary }}
              >
                {text}
              </p>
            ))
          ) : showStreamingWaitingState ? (
            <p
              className="inline-flex items-center gap-2 text-sm italic"
              data-testid="workspace-message-streaming-waiting"
              style={{ color: theme.textTertiary }}
            >
              <span
                aria-hidden="true"
                className="h-1.5 w-1.5 animate-pulse rounded-full"
                style={{ backgroundColor: theme.textTertiary }}
              />
              Waiting for response…
            </p>
          ) : (
            <p className="text-sm italic" style={{ color: theme.textTertiary }}>
              No message content.
            </p>
          )}
        </div>
        {message.files.length ? (
          <div className="mt-2 flex flex-wrap gap-2">
            {message.files.map((file) => (
              <span
                className="rounded-full border px-2 py-1 text-xs"
                key={`${message.id}-${file}`}
                style={{
                  backgroundColor: theme.surfaceMuted,
                  borderColor: theme.panelBorder,
                  color: theme.textSecondary,
                }}
              >
                {file}
              </span>
            ))}
          </div>
        ) : null}
      </div>
    </article>
  );
}

function PlanningFallback({
  run,
  theme,
}: {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
}) {
  return (
    <article className="flex items-start gap-3">
      <MessageAvatar role="assistant" theme={theme} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          <span className="font-medium" style={{ color: theme.textPrimary }}>
            {run.agentName}
          </span>
          <span
            className="rounded-full px-2 py-0.5 text-[10px] uppercase tracking-[0.08em]"
            style={{
              backgroundColor: theme.pillBg,
              border: `1px solid ${theme.pillBorder}`,
              color: theme.textSecondary,
            }}
          >
            Planning
          </span>
          <span style={{ color: theme.textTertiary }}>{run.startedAt}</span>
        </div>
        <p className="mt-1 text-sm" style={{ color: theme.textPrimary }}>
          I&apos;ll run this in {run.totalSteps} steps and share evidence as I
          go.
        </p>
        <StepListCard plan={run.plan} theme={theme} />
        <ToolChoiceCard toolChoices={run.toolChoices} theme={theme} />
      </div>
    </article>
  );
}

function EmptyConversationState({ theme }: { theme: WorkspaceTheme }) {
  return (
    <div
      className="rounded-2xl border px-6 py-8 text-center shadow-sm"
      style={{
        backgroundColor: theme.panelBg,
        borderColor: theme.panelBorder,
      }}
    >
      <p
        className="text-[11px] font-semibold uppercase tracking-[0.12em]"
        style={{ color: theme.textTertiary }}
      >
        Conversation
      </p>
      <h3
        className="mt-2 text-base font-semibold"
        style={{ color: theme.textPrimary }}
      >
        No messages yet
      </h3>
      <p className="mt-2 text-sm" style={{ color: theme.textSecondary }}>
        Send a prompt to start this workspace conversation.
      </p>
    </div>
  );
}

export function ConversationThread({
  run,
  theme,
  messages,
  isLoadingMessages = false,
  messagesError = null,
  onRetryMessages,
}: ConversationThreadProps) {
  const chronologicalMessages = [...messages]
    .filter(isRenderableConversationMessage)
    .sort(compareMessagesChronologically);
  const hasPlanningFallback = run.plan.length > 0 || run.toolChoices.length > 0;

  return (
    <section className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 py-4">
      <div
        className="w-full max-w-[760px] space-y-4 self-center"
        data-testid="conversation-centered-column"
      >
        {isLoadingMessages ? (
          <div
            className="flex min-h-[240px] items-center justify-center rounded-2xl border px-6 py-8 text-center"
            data-testid="workspace-messages-loading"
            style={{
              backgroundColor: theme.panelBg,
              borderColor: theme.panelBorder,
              color: theme.textSecondary,
            }}
          >
            Loading conversation messages…
          </div>
        ) : messagesError ? (
          <div
            className="rounded-2xl border px-6 py-5 shadow-sm"
            data-testid="workspace-messages-error"
            style={{
              backgroundColor: theme.surfaceError,
              borderColor: theme.surfaceErrorBorder,
            }}
          >
            <p className="text-sm font-semibold" style={{ color: theme.error }}>
              Could not load conversation messages.
            </p>
            <p className="mt-2 text-sm" style={{ color: theme.textPrimary }}>
              {messagesError.message}
            </p>
            {onRetryMessages ? (
              <button
                className="mt-4 rounded-md px-3 py-2 text-sm font-medium"
                onClick={onRetryMessages}
                style={{
                  backgroundColor: theme.primaryStrong,
                  color: theme.pageBg,
                }}
                type="button"
              >
                Retry
              </button>
            ) : null}
          </div>
        ) : chronologicalMessages.length ? (
          <>
            {/* Message list is the chat timeline; run events remain audit/trace/debug data. */}
            {chronologicalMessages.map((message) => (
              <MessageArticle
                key={message.id}
                message={message}
                run={run}
                theme={theme}
              />
            ))}
          </>
        ) : hasPlanningFallback ? (
          <PlanningFallback run={run} theme={theme} />
        ) : (
          <EmptyConversationState theme={theme} />
        )}
      </div>
    </section>
  );
}
