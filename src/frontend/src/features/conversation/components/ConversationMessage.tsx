
import { ChevronDown } from "lucide-react";

import { ContentBlockDisplay } from "@/components/core/chatComponents/ContentBlockDisplay";
import { SanitizedMarkdown } from "@/components/core/sanitizedMarkdown";
import { cn } from "@/utils/utils";

import type { ConversationMessage as ConversationMessageType } from "../contracts/conversationTypes";
import {
  formatChatReply,
  getRecordedSql,
  getRecordedResultPreview,
  splitSqlReply,
} from "../utils/conversationSql";
import { getConversationMessageBody } from "../utils/normalizeConversationMessage";
import { resolveConversationDisplayName } from "../utils/resolveConversationDisplayName";
import { ConversationVisualizations } from "../visualizations/ConversationVisualizations";
import {
  extractDataPresentations,
  parseDataPresentation,
} from "../visualizations/presentation";
import { ConversationFileList } from "./ConversationFileList";
import { ConversationMessageActions } from "./ConversationMessageActions";
import { ConversationMessageHeader } from "./ConversationMessageHeader";

export type ConversationMessageProps = {
  message: ConversationMessageType;
  currentUserName?: string | null;
  runAgentName?: string | null;
  className?: string;
  showSql?: boolean;
};

const getAvatarInitials = (
  message: ConversationMessageType,
  displayName: string,
) => {
  if (message.role === "user") {
    return "U";
  }

  if (message.role === "assistant") {
    return "JAI";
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
  showSql = false,
}: ConversationMessageProps) {
  const originalBody = getConversationMessageBody(message);

  const extracted = originalBody.map((text) =>
    message.role === "assistant" && !message.streaming
      ? extractDataPresentations(text)
      : { text, presentations: [] },
  );

  const body = extracted.map((part) => part.text).filter(Boolean);

  const presentations =
    message.role === "assistant" && !message.streaming
      ? [
          ...extracted.flatMap((part) => part.presentations),
          ...message.contentBlocks
            .map(parseDataPresentation)
            .filter(
              (value): value is NonNullable<typeof value> => !!value,
            ),
        ]
          .filter(
            (value, index, values) =>
              values.findIndex(
                (other) =>
                  JSON.stringify(other) === JSON.stringify(value),
              ) === index,
          )
          .slice(0, 2)
      : [];

  const resultPreview =
    message.role === "assistant" &&
    !body.some((text) =>
      /\|[^\n]+\|\s*\n\s*\|[ :|-]+\|/.test(text),
    )
      ? getRecordedResultPreview(message)
      : undefined;

  const displayName = resolveConversationDisplayName({
    message,
    currentUserName,
    runAgentName,
  });

  const showStreamingWaitingState =
    message.streaming === true &&
    message.role === "assistant" &&
    body.length === 0;

  return (
    <article
      className={cn(
        "group relative flex items-start gap-3 py-4",
        message.role === "user" &&
          "ml-auto w-fit max-w-[85%] flex-row-reverse",
        className,
      )}
      data-testid="workspace-message"
    >
      <div
        className={cn(
          "flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-[9px] font-semibold",
          message.role === "assistant"
            ? "border border-primary/10 bg-primary/5 text-primary"
            : "bg-muted text-muted-foreground",
        )}
      >
        {getAvatarInitials(message, displayName)}
      </div>

      <div
        className={cn(
          "min-w-0 flex-1",
          message.role === "user" && "flex flex-col items-end",
        )}
      >
        <div
          className={cn(
            "flex items-start gap-3",
            message.role === "user"
              ? "justify-end"
              : "w-full justify-between",
          )}
        >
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
            "mt-2 w-fit max-w-full rounded-xl border px-4 py-3",
            message.role === "user"
              ? "border-primary/10 bg-primary/5"
              : "border-border/60 bg-muted/30",
            message.error &&
              "border border-destructive/30 bg-destructive/10 p-3",
          )}
        >
          <section
            className="prose prose-sm max-w-none break-words leading-6 text-foreground dark:prose-invert prose-p:my-2 prose-ul:my-2 prose-ol:my-2 prose-li:my-1 prose-table:my-3 prose-table:text-sm prose-th:border prose-th:border-border prose-th:px-2 prose-th:py-1 prose-td:border prose-td:border-border prose-td:px-2 prose-td:py-1 prose-pre:my-3 prose-pre:overflow-x-auto prose-code:break-words [&_table]:block [&_table]:overflow-x-auto"
            data-testid="workspace-message-body"
          >
            {body.length ? (
              body.map((text, index) => {
                const { prose, sql: replySql } =
                  message.role === "assistant"
                    ? splitSqlReply(text)
                    : { prose: text, sql: [] };

                const sql = replySql.length
                  ? replySql
                  : index === 0
                    ? getRecordedSql(message)
                    : [];

                return (
                  <div key={`${message.id}-body-${index}`}>
                    {prose && (
                      <SanitizedMarkdown
                        chatMessage={
                          message.role === "assistant"
                            ? formatChatReply(prose)
                            : prose
                        }
                        className="break-words"
                        emptyMessage=""
                        isEmpty={false}
                      />
                    )}

                    {showSql && sql.length > 0 && (
                      <details className="not-prose mt-3 rounded-xl border border-border bg-muted/20">
                        <summary className="flex cursor-pointer list-none items-center justify-between gap-3 px-4 py-3 text-sm font-medium [&::-webkit-details-marker]:hidden">
                          SQL query · Read-only
                          <ChevronDown
                            aria-hidden="true"
                            className="h-4 w-4 shrink-0 text-muted-foreground"
                          />
                        </summary>

                        <pre className="m-0 overflow-x-auto border-t border-border p-4 text-xs leading-6">
                          <code aria-label="Read-only SQL query">
                            {sql.join("\n\n")}
                          </code>
                        </pre>
                      </details>
                    )}
                  </div>
                );
              })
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

            {resultPreview && (
              <div className="not-prose mt-4">
                <p className="mb-2 text-xs font-medium text-muted-foreground">
                  Recorded results
                  {resultPreview.truncated
                    ? " · Truncated tool preview"
                    : ""}
                </p>

                <div className="max-w-full overflow-x-auto rounded-lg border border-border">
                  <table className="w-full whitespace-nowrap text-left text-xs">
                    <thead className="bg-muted/50">
                      <tr>
                        {resultPreview.columns.map((column, index) => (
                          <th
                            key={index}
                            className="border-b border-border px-3 py-2 font-medium"
                          >
                            {column}
                          </th>
                        ))}
                      </tr>
                    </thead>

                    <tbody>
                      {resultPreview.rows.map((row, index) => (
                        <tr
                          key={index}
                          className="border-b border-border/40 last:border-0"
                        >
                          {row.map((cell, column) => (
                            <td
                              key={column}
                              className="px-3 py-2 tabular-nums"
                            >
                              {cell}
                            </td>
                          ))}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {presentations.map((presentation, index) => (
              <ConversationVisualizations
                key={index}
                presentation={presentation}
              />
            ))}
          </section>
        </div>

        <ConversationFileList
          className="mt-3 flex flex-wrap gap-2"
          files={message.files}
          messageId={message.id}
        />
      </div>
    </article>
  );
}
