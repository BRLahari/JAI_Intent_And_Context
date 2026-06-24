import type { UseMutationResult } from "@tanstack/react-query";
import { getFetchCredentials } from "@/customization/utils/get-fetch-credentials";
import type { WorkspacePromptAiRenameGeneration } from "@/features/agent-workspace/contracts/workspaceUiTypes";
import type { useMutationFunctionType } from "@/types/api";
import { isUuidEvidenceScopeId } from "@/utils/evidenceScope";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export type WorkspaceRunMessageStreamEvent = {
  type: string;
  data?: string;
  lastEventId?: string;
};

export interface WorkspaceRunMessageStreamRequest {
  runId: string;
  text: string;
  files?: string[];
  evidenceScopeId?: string;
  agentName?: string;
  sessionDisplayTitleGeneration?: WorkspacePromptAiRenameGeneration;
  signal?: AbortSignal;
  onEvent?: (event: WorkspaceRunMessageStreamEvent) => void;
  refetchTraceOnSuccess?: boolean;
}

export interface WorkspaceRunMessageStreamResponse {
  runId: string;
}

export class WorkspaceRunMessageStreamError extends Error {
  status?: number;
  reason?: string;

  constructor(message: string, options?: { status?: number; reason?: string }) {
    super(message);
    this.name = "WorkspaceRunMessageStreamError";
    this.status = options?.status;
    this.reason = options?.reason;
  }
}

type WorkspaceRunMessageStreamBody = {
  text: string;
  files: string[];
  evidenceScopeId?: string;
  agentName?: string;
  sessionDisplayTitleGeneration?: WorkspacePromptAiRenameGeneration;
};

type ParsedServerSentEvent = {
  type: string;
  data?: string;
  lastEventId?: string;
};

const parseWorkspaceStreamEvent = (
  rawEvent: string,
): ParsedServerSentEvent | undefined => {
  const trimmedEvent = rawEvent.trim();

  if (!trimmedEvent) {
    return undefined;
  }

  if (!trimmedEvent.includes(":") || trimmedEvent.startsWith("{")) {
    // Accept legacy JSON/newline-delimited chunks as default message events so
    // older SSE producers remain compatible with the normalized stream reducer.
    return { type: "message", data: trimmedEvent };
  }

  let type = "message";
  let lastEventId: string | undefined;
  const dataLines: string[] = [];

  for (const rawLine of trimmedEvent.split(/\r?\n/)) {
    const line = rawLine.trimEnd();

    if (!line || line.startsWith(":")) {
      continue;
    }

    const separatorIndex = line.indexOf(":");
    const field = separatorIndex === -1 ? line : line.slice(0, separatorIndex);
    const value =
      separatorIndex === -1
        ? ""
        : line.slice(separatorIndex + 1).replace(/^ /, "");

    switch (field) {
      case "event":
        type = value || "message";
        break;
      case "data":
        dataLines.push(value);
        break;
      case "id":
        lastEventId = value;
        break;
    }
  }

  const data = dataLines.join("\n");

  if (!data) {
    return undefined;
  }

  return { type, data, lastEventId };
};

const buildStreamRequestBody = ({
  text,
  files,
  evidenceScopeId,
  agentName,
  sessionDisplayTitleGeneration,
}: WorkspaceRunMessageStreamRequest): WorkspaceRunMessageStreamBody => ({
  text,
  files: files ?? [],
  ...(isUuidEvidenceScopeId(evidenceScopeId) ? { evidenceScopeId } : {}),
  ...(agentName ? { agentName } : {}),
  ...(sessionDisplayTitleGeneration?.enabled &&
  sessionDisplayTitleGeneration.provider &&
  sessionDisplayTitleGeneration.name
    ? { sessionDisplayTitleGeneration }
    : {}),
});

export async function postWorkspaceRunMessageStream({
  runId,
  signal,
  onEvent,
  ...request
}: WorkspaceRunMessageStreamRequest): Promise<WorkspaceRunMessageStreamResponse> {
  const response = await fetch(
    `${getURL("WORKSPACE")}/runs/${runId}/messages/stream`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "text/event-stream",
      },
      body: JSON.stringify(buildStreamRequestBody({ runId, ...request })),
      credentials: getFetchCredentials(),
      signal,
    },
  );

  if (!response.ok) {
    const errorText = await response.text();
    let errorMessage = "Unable to stream workspace message";
    let reason: string | undefined;

    try {
      const errorJson = JSON.parse(errorText) as {
        detail?: string | { message?: string; reason?: string };
        message?: string;
        reason?: string;
      };
      if (typeof errorJson.detail === "object" && errorJson.detail !== null) {
        errorMessage =
          errorJson.detail.message ?? errorJson.message ?? errorMessage;
        reason = errorJson.detail.reason ?? errorJson.reason;
      } else {
        errorMessage = errorJson.detail ?? errorJson.message ?? errorMessage;
        reason = errorJson.reason;
      }
    } catch {
      errorMessage = errorText || errorMessage;
    }

    throw new WorkspaceRunMessageStreamError(errorMessage, {
      status: response.status,
      reason,
    });
  }

  const reader = response.body?.getReader();

  if (!reader) {
    throw new Error("Workspace message stream did not return a response body.");
  }

  const decoder = new TextDecoder();
  let buffer = "";

  try {
    while (true) {
      const { done, value } = await reader.read();

      if (done) {
        break;
      }

      buffer += decoder.decode(value, { stream: true });
      const eventBlocks = buffer.split(/\r?\n\r?\n/);
      buffer = eventBlocks.pop() ?? "";

      for (const eventBlock of eventBlocks) {
        const event = parseWorkspaceStreamEvent(eventBlock);

        if (signal?.aborted) {
          return { runId };
        }

        if (event) {
          onEvent?.(event);
        }
      }
    }

    buffer += decoder.decode();
    const finalEvent = parseWorkspaceStreamEvent(buffer);

    if (signal?.aborted) {
      return { runId };
    }

    if (finalEvent) {
      onEvent?.(finalEvent);
    }
  } finally {
    reader.releaseLock();
  }

  return { runId };
}

export const usePostWorkspaceRunMessageStream: useMutationFunctionType<
  undefined,
  WorkspaceRunMessageStreamRequest,
  WorkspaceRunMessageStreamResponse
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();
  const userOnSuccess = options?.onSuccess;

  const mutation: UseMutationResult<
    WorkspaceRunMessageStreamResponse,
    Error,
    WorkspaceRunMessageStreamRequest
  > = mutate(
    ["usePostWorkspaceRunMessageStream"],
    postWorkspaceRunMessageStream,
    {
      ...options,
      retry: options?.retry ?? false,
      onSuccess: (data, variables, context, mutation) => {
        const messageVariables = variables as
          | WorkspaceRunMessageStreamRequest
          | undefined;
        const runId = messageVariables?.runId;

        if (!runId) {
          userOnSuccess?.(data, variables, context, mutation);
          return;
        }

        queryClient.invalidateQueries({
          queryKey: ["useGetWorkspaceRunMessages", runId],
        });
        queryClient.invalidateQueries({
          queryKey: ["useGetWorkspaceRunDetail", runId],
        });
        queryClient.invalidateQueries({
          queryKey: ["useGetWorkspaceRunTopBar", runId],
        });
        queryClient.invalidateQueries({
          queryKey: ["useGetWorkspaceRunEvents", runId],
        });
        queryClient.invalidateQueries({
          queryKey: ["useGetWorkspaceRunGuardrails", runId],
        });

        if (messageVariables.refetchTraceOnSuccess) {
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunTrace", runId],
          });
          queryClient.invalidateQueries({
            queryKey: ["useGetWorkspaceRunTraceSummary", runId],
          });
        }

        userOnSuccess?.(data, variables, context, mutation);
      },
    },
  );

  return mutation;
};
