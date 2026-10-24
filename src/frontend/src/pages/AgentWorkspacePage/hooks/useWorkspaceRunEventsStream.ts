import { useEffect, useRef, useState } from "react";
import { getURL } from "@/controllers/API/helpers/constants";
import type {
  WorkspaceRunEventType,
  WorkspaceRunStreamEvent,
} from "@/features/agent-workspace/contracts/workspaceRunEvents";
import { WORKSPACE_RUN_EVENT_TYPES } from "@/features/agent-workspace/contracts/workspaceRunEvents";
import { createWorkspaceEventReplayGuard } from "./workspaceEventReplayGuard";

export type WorkspaceRunStreamStatus =
  | "idle"
  | "connecting"
  | "open"
  | "error"
  | "unavailable";

export type WorkspaceRunStreamUrl =
  | "runs"
  | "events"
  | ((runId: string) => string);

export type WorkspaceRunEventsStreamCallbacks = {
  onEvent?: (event: WorkspaceRunStreamEvent) => void;
  onCanonicalEvent?: (
    event: WorkspaceRunStreamEvent & { type: WorkspaceRunEventType },
  ) => void;
  onOpen?: () => void;
  onError?: (message: string) => void;
};

export type UseWorkspaceRunEventsStreamOptions = {
  streamUrl?: WorkspaceRunStreamUrl;
  maxRetries?: number;
  initialRetryDelayMs?: number;
  maxRetryDelayMs?: number;
};

const DEFAULT_MAX_RETRIES = 5;
const DEFAULT_INITIAL_RETRY_DELAY_MS = 1000;
const DEFAULT_MAX_RETRY_DELAY_MS = 30000;

const getStreamUrl = (runId: string, streamUrl?: WorkspaceRunStreamUrl) => {
  if (typeof streamUrl === "function") {
    return streamUrl(runId);
  }

  const streamPath = streamUrl === "events" ? "events/stream" : "stream";
  return `${getURL("WORKSPACE")}/runs/${runId}/${streamPath}`;
};

const getRetryDelay = (
  retryCount: number,
  initialRetryDelayMs: number,
  maxRetryDelayMs: number,
) =>
  Math.min(
    initialRetryDelayMs * 2 ** Math.max(retryCount - 1, 0),
    maxRetryDelayMs,
  );

const CANONICAL_EVENT_TYPES = new Set<string>(WORKSPACE_RUN_EVENT_TYPES);

const getCanonicalTypeFromMessage = (
  event: MessageEvent,
): WorkspaceRunEventType | undefined => {
  if (typeof event.data !== "string") {
    return undefined;
  }

  try {
    const envelope = JSON.parse(event.data) as Record<string, unknown>;
    const candidate = envelope.type ?? envelope.event ?? envelope.eventType;
    return typeof candidate === "string" && CANONICAL_EVENT_TYPES.has(candidate)
      ? (candidate as WorkspaceRunEventType)
      : undefined;
  } catch {
    return undefined;
  }
};

export const useWorkspaceRunEventsStream = (
  runId: string | undefined,
  callbacks: WorkspaceRunEventsStreamCallbacks = {},
  options: UseWorkspaceRunEventsStreamOptions = {},
) => {
  const [status, setStatus] = useState<WorkspaceRunStreamStatus>("idle");
  const [errorMessage, setErrorMessage] = useState<string>();
  const callbacksRef = useRef(callbacks);
  const optionsRef = useRef(options);

  useEffect(() => {
    callbacksRef.current = callbacks;
  }, [callbacks]);

  useEffect(() => {
    optionsRef.current = options;
  }, [options]);

  useEffect(() => {
    if (!runId) {
      setStatus("idle");
      setErrorMessage(undefined);
      return;
    }

    if (typeof EventSource === "undefined") {
      const message = "Workspace run streaming is unavailable in this browser.";
      setStatus("unavailable");
      setErrorMessage(message);
      callbacksRef.current.onError?.(message);
      return;
    }

    let eventSource: EventSource | undefined;
    let retryTimeoutId: number | undefined;
    let closed = false;
    let retryCount = 0;
    const acceptEvent = createWorkspaceEventReplayGuard();

    const closeEventSource = () => {
      eventSource?.close();
      eventSource = undefined;
    };

    const connect = () => {
      if (closed) {
        return;
      }

      closeEventSource();
      setStatus("connecting");
      setErrorMessage(undefined);

      const currentOptions = optionsRef.current;
      const source = new EventSource(
        getStreamUrl(runId, currentOptions.streamUrl),
      );
      eventSource = source;

      const emitEvent = (
        event: MessageEvent,
        canonicalType?: WorkspaceRunEventType,
      ) => {
        const streamEvent = {
          type: event.type,
          data: typeof event.data === "string" ? event.data : undefined,
          lastEventId: event.lastEventId,
        };
        if (
          !acceptEvent({
            ...streamEvent,
            type: canonicalType ?? streamEvent.type,
          })
        )
          return;

        callbacksRef.current.onEvent?.(streamEvent);

        if (canonicalType) {
          callbacksRef.current.onCanonicalEvent?.({
            ...streamEvent,
            type: canonicalType,
          });
        }
      };

      source.onopen = () => {
        if (closed) {
          return;
        }
        setStatus("open");
        setErrorMessage(undefined);
        callbacksRef.current.onOpen?.();
      };

      source.onmessage = (event) =>
        emitEvent(event, getCanonicalTypeFromMessage(event));

      for (const eventType of WORKSPACE_RUN_EVENT_TYPES) {
        source.addEventListener(eventType, (event) =>
          emitEvent(event, eventType),
        );
      }

      source.onerror = () => {
        if (closed) {
          return;
        }

        closeEventSource();
        retryCount += 1;
        const maxRetries = currentOptions.maxRetries ?? DEFAULT_MAX_RETRIES;
        const message =
          retryCount > maxRetries
            ? "Workspace run stream disconnected after retrying."
            : "Workspace run stream disconnected; retrying.";
        setStatus("error");
        setErrorMessage(message);
        callbacksRef.current.onError?.(message);

        if (retryCount > maxRetries) {
          return;
        }

        retryTimeoutId = window.setTimeout(
          connect,
          getRetryDelay(
            retryCount,
            currentOptions.initialRetryDelayMs ??
              DEFAULT_INITIAL_RETRY_DELAY_MS,
            currentOptions.maxRetryDelayMs ?? DEFAULT_MAX_RETRY_DELAY_MS,
          ),
        );
      };
    };

    connect();

    return () => {
      closed = true;
      if (retryTimeoutId !== undefined) {
        window.clearTimeout(retryTimeoutId);
      }
      closeEventSource();
    };
  }, [runId]);

  return { status, errorMessage };
};
