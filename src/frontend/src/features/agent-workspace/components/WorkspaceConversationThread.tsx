import type React from "react";
import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace";
import { ConversationTimeline } from "@/features/conversation/components/ConversationTimeline";
import { normalizeConversationMessages } from "@/features/conversation/utils/normalizeConversationMessage";
import type { AgentWorkspaceRun } from "../contracts/agentWorkspaceRun";

type WorkspaceConversationTheme = {
  surfaceBlue: string;
  surfaceBlueBorder: string;
  primaryStrong: string;
  textPrimary: string;
  textSecondary: string;
  textTertiary: string;
  pillBg: string;
  pillBorder: string;
};

type WorkspaceConversationThreadProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceConversationTheme;
  messages: WorkspaceRunMessageRead[];
  isLoadingMessages?: boolean;
  messagesError?: Error | null;
  onRetryMessages?: () => void;
  planningFallback?: React.ReactNode;
  agentName?: string | null;
};

const PLACEHOLDER_AGENT_NAMES = new Set([
  "-",
  "—",
  "–",
  "unknown",
  "null",
  "undefined",
]);

const getValidAgentName = (name?: string | null) => {
  const trimmedName = name?.trim();

  if (!trimmedName || PLACEHOLDER_AGENT_NAMES.has(trimmedName.toLowerCase())) {
    return undefined;
  }

  return trimmedName;
};

const buildDefaultPlanningFallback = (run: AgentWorkspaceRun) => {
  if (!run.plan.length && !run.toolChoices.length) {
    return undefined;
  }

  const selectedTool =
    run.toolChoices.find((tool) => tool.selected) ?? run.toolChoices[0];

  return (
    <article className="flex items-start gap-3">
      <div className="min-w-0 flex-1">
        {selectedTool ? (
          <section className="mt-2 rounded-lg border p-3">
            <p>Tool choice — {selectedTool.name}</p>
            <p>Selected: {selectedTool.name}</p>
          </section>
        ) : null}
      </div>
    </article>
  );
};

export function WorkspaceConversationThread({
  run,
  messages,
  isLoadingMessages = false,
  messagesError = null,
  onRetryMessages,
  planningFallback,
  agentName,
}: WorkspaceConversationThreadProps) {
  return (
    <ConversationTimeline
      messages={normalizeConversationMessages(
        messages as unknown as Record<string, unknown>[],
      )}
      isLoading={isLoadingMessages}
      error={messagesError}
      onRetry={onRetryMessages}
      currentUserName="User"
      runAgentName={
        getValidAgentName(agentName) ?? getValidAgentName(run.agentName)
      }
      emptyTitle="No messages yet"
      emptyDescription="Send a prompt to start this workspace conversation."
      fallback={planningFallback ?? buildDefaultPlanningFallback(run)}
    />
  );
}
