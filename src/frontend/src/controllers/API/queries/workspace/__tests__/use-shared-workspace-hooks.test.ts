import { TextDecoder } from "node:util";

const mockApiGet = jest.fn();
const mockApiPost = jest.fn();
const mockApiPatch = jest.fn();
const mockApiDelete = jest.fn();
const mockInvalidateQueries = jest.fn();
const WORKSPACE_UUID_SCOPE_ID = "123e4567-e89b-42d3-a456-426614174000";
const mockQuery = jest.fn(
  (_key: unknown, fn: MockQueryFn, _options?: MockQueryOptions) => ({
    refetch: fn,
  }),
);

jest.mock("@/controllers/API/api", () => ({
  api: {
    delete: mockApiDelete,
    get: mockApiGet,
    patch: mockApiPatch,
    post: mockApiPost,
  },
}));

jest.mock("@/controllers/API/helpers/constants", () => ({
  getURL: jest.fn(() => "/api/v1/workspace"),
}));

type MockMutationOptions = {
  onSuccess?: (
    data: unknown,
    variables: Record<string, unknown>,
    context: unknown,
    mutation: unknown,
  ) => void;
  onSettled?: (
    data: unknown,
    error: unknown,
    variables: Record<string, unknown>,
  ) => void;
};

type MockQueryOptions = {
  enabled?: boolean;
};

type MockMutationFn = (payload: Record<string, unknown>) => Promise<unknown>;
type MockQueryFn = () => Promise<unknown>;

jest.mock("@/controllers/API/services/request-processor", () => ({
  UseRequestProcessor: jest.fn(() => ({
    mutate: jest.fn(
      (_key: unknown, fn: MockMutationFn, options?: MockMutationOptions) => ({
        mutate: async (payload: Record<string, unknown>) => {
          try {
            const result = await fn(payload);
            options?.onSuccess?.(result, payload, undefined, undefined);
            options?.onSettled?.(result, null, payload);
            return result;
          } catch (error) {
            options?.onSettled?.(undefined, error, payload);
            throw error;
          }
        },
      }),
    ),
    query: mockQuery,
    queryClient: {
      invalidateQueries: mockInvalidateQueries,
    },
  })),
}));

import { useDeleteSharedWorkspaceSession } from "../use-delete-shared-session";
import { useGetWorkspaceEvidenceScopes } from "../use-get-evidence-scopes";
import { useGetWorkspaceRunEvents } from "../use-get-run-events";
import { useGetWorkspaceRunExport } from "../use-get-run-export";
import { useGetWorkspaceRunGuardrails } from "../use-get-run-guardrails";
import { useGetWorkspaceRunMemory } from "../use-get-run-memory";
import { useGetWorkspaceRunMemoryExport } from "../use-get-run-memory-export";
import { useGetWorkspaceRunMessages } from "../use-get-run-messages";
import { useGetWorkspaceRunOps } from "../use-get-run-ops";
import { useGetWorkspaceRunTopBar } from "../use-get-run-topbar";
import { useGetWorkspaceRunTrace } from "../use-get-run-trace";
import { useGetWorkspaceRunTraceSummary } from "../use-get-run-trace-summary";
import { useGetSharedWorkspaceSessions } from "../use-get-shared-sessions";
import { usePatchRenameSharedWorkspaceSession } from "../use-patch-rename-shared-session";
import { usePatchWorkspaceRun } from "../use-patch-run";
import type { WorkspaceApprovalRequestRead } from "../use-post-approval-resolve";
import { usePostWorkspaceApprovalResolve } from "../use-post-approval-resolve";
import { usePostCreateSharedWorkspaceRun } from "../use-post-create-shared-run";
import { usePostWorkspaceRunAttachment } from "../use-post-run-attachment";
import { usePostWorkspaceRunBranch } from "../use-post-run-branch";
import { usePostWorkspaceRunCancel } from "../use-post-run-cancel";
import { usePostWorkspaceRunMemoryRollback } from "../use-post-run-memory-rollback";
import { usePostWorkspaceRunMessage } from "../use-post-run-message";
import {
  postWorkspaceRunMessageStream,
  usePostWorkspaceRunMessageStream,
} from "../use-post-run-message-stream";

describe("shared workspace hooks", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("gets shared workspace sessions from the source flow", async () => {
    const sessions = { items: [], nextCursor: null };
    mockApiGet.mockResolvedValue({ data: sessions });

    const query = useGetSharedWorkspaceSessions({
      sourceFlowId: "source-flow-1",
      q: "revenue",
      status: ["RUNNING", "FAILED"],
      limit: 10,
    });
    const result = await query.refetch();

    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/shared/flows/source-flow-1/sessions",
      {
        params: {
          q: "revenue",
          status: ["RUNNING", "FAILED"],
          limit: 10,
        },
      },
    );
    expect(mockApiGet).not.toHaveBeenCalledWith(
      "/api/v1/workspace/flows/source-flow-1/sessions",
      expect.anything(),
    );
    expect(mockApiGet.mock.calls.map(([url]) => url)).not.toContain(
      "/api/v1/workspace/flows/source-flow-1/sessions",
    );
    expect(result).toEqual(sessions);
  });

  it("serializes shared session filters and cursor params for loading more", async () => {
    const sessions = { items: [], nextCursor: "next-cursor" };
    mockApiGet.mockResolvedValue({ data: sessions });

    const query = useGetSharedWorkspaceSessions({
      sourceFlowId: "source-flow-1",
      q: "codex-browser-test-no-match",
      status: ["FAILED"],
      limit: 25,
      cursor: "cursor-1",
    });
    const result = await query.refetch();

    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/shared/flows/source-flow-1/sessions",
      {
        params: {
          q: "codex-browser-test-no-match",
          status: ["FAILED"],
          limit: 25,
          cursor: "cursor-1",
        },
      },
    );
    expect(result).toEqual(sessions);
  });

  it("gets workspace evidence scopes with optional filters", async () => {
    const scopes = {
      items: [
        {
          id: WORKSPACE_UUID_SCOPE_ID,
          scope: "finance_curated",
          tenantId: "tenant-1",
          runCount: 3,
        },
      ],
    };
    mockApiGet.mockResolvedValue({ data: scopes });

    const query = useGetWorkspaceEvidenceScopes({
      flowId: "flow-1",
      tenantId: "tenant-1",
    });
    const result = await query.refetch();

    expect(mockQuery).toHaveBeenCalledWith(
      ["useGetWorkspaceEvidenceScopes", "flow-1", "tenant-1"],
      expect.any(Function),
      expect.objectContaining({
        enabled: true,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/evidence-scopes",
      {
        params: {
          flow_id: "flow-1",
          tenant_id: "tenant-1",
        },
      },
    );
    expect(result).toEqual(scopes);
  });

  it("gets workspace run events with filters and maps eventType to backend type", async () => {
    const events = {
      items: [
        {
          id: "event-1",
          runId: "run-1",
          sequence: 1,
          eventType: "trace.event.created",
          actor: "agent",
          summary: "Trace event recorded",
          createdAt: "2026-01-03T12:00:00Z",
          level: "warning",
          payload: { level: "warning" },
        },
      ],
      nextCursor: "cursor-2",
    };
    mockApiGet.mockResolvedValue({ data: events });

    const query = useGetWorkspaceRunEvents({
      runId: "run-1",
      level: "warning",
      eventType: "trace.event.created",
      limit: 25,
      cursor: "cursor-1",
    });
    const result = await query.refetch();

    expect(mockQuery).toHaveBeenCalledWith(
      [
        "useGetWorkspaceRunEvents",
        "run-1",
        "warning",
        "trace.event.created",
        25,
        "cursor-1",
      ],
      expect.any(Function),
      expect.objectContaining({
        enabled: true,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/events",
      {
        params: {
          level: "warning",
          type: "trace.event.created",
          limit: 25,
          cursor: "cursor-1",
        },
      },
    );
    expect(result).toEqual(events);
  });

  it("keeps workspace run events disabled without a run id or when options disable it", () => {
    useGetWorkspaceRunEvents({
      runId: undefined,
      level: "error",
      eventType: "approval.created",
      limit: 10,
      cursor: "cursor-1",
    });

    expect(mockQuery).toHaveBeenLastCalledWith(
      [
        "useGetWorkspaceRunEvents",
        undefined,
        "error",
        "approval.created",
        10,
        "cursor-1",
      ],
      expect.any(Function),
      expect.objectContaining({
        enabled: false,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).not.toHaveBeenCalled();

    useGetWorkspaceRunEvents({ runId: "run-1" }, { enabled: false });

    expect(mockQuery).toHaveBeenLastCalledWith(
      [
        "useGetWorkspaceRunEvents",
        "run-1",
        undefined,
        undefined,
        undefined,
        undefined,
      ],
      expect.any(Function),
      expect.objectContaining({
        enabled: false,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).not.toHaveBeenCalled();
  });

  it("does not allow query options to enable workspace run events without a run id", () => {
    useGetWorkspaceRunEvents({ runId: undefined }, { enabled: true });

    expect(mockQuery).toHaveBeenLastCalledWith(
      [
        "useGetWorkspaceRunEvents",
        undefined,
        undefined,
        undefined,
        undefined,
        undefined,
      ],
      expect.any(Function),
      expect.objectContaining({
        enabled: false,
        refetchOnWindowFocus: false,
      }),
    );
  });

  it("gets workspace run messages with pagination params", async () => {
    const messages = {
      items: [
        {
          id: "message-1",
          sessionId: "session-1",
          timestamp: "2026-01-03T12:00:00Z",
          actor: "user",
          sender: "User",
          senderName: "User",
          text: "Follow up",
          files: [],
          error: false,
          edit: false,
          category: "message",
          contentBlocks: [],
        },
      ],
      nextCursor: null,
    };
    mockApiGet.mockResolvedValue({ data: messages });

    const query = useGetWorkspaceRunMessages({
      runId: "run-1",
      limit: 25,
      cursor: "cursor-1",
      order_by: "timestamp",
    });
    const result = await query.refetch();

    expect(mockQuery).toHaveBeenCalledWith(
      ["useGetWorkspaceRunMessages", "run-1", 25, "cursor-1", "timestamp"],
      expect.any(Function),
      expect.objectContaining({
        enabled: true,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/messages",
      {
        params: {
          limit: 25,
          cursor: "cursor-1",
          order_by: "timestamp",
        },
      },
    );
    expect(result).toEqual(messages);
  });

  it("keeps workspace run messages disabled when run id or options disable it", () => {
    useGetWorkspaceRunMessages({
      runId: undefined,
      limit: 10,
      cursor: null,
      order_by: "timestamp",
    });

    expect(mockQuery).toHaveBeenLastCalledWith(
      ["useGetWorkspaceRunMessages", undefined, 10, null, "timestamp"],
      expect.any(Function),
      expect.objectContaining({
        enabled: false,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).not.toHaveBeenCalled();

    useGetWorkspaceRunMessages({ runId: "run-1" }, { enabled: false });

    expect(mockQuery).toHaveBeenLastCalledWith(
      ["useGetWorkspaceRunMessages", "run-1", undefined, undefined, undefined],
      expect.any(Function),
      expect.objectContaining({
        enabled: false,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).not.toHaveBeenCalled();
  });

  it("gets workspace run memory by run id", async () => {
    const memory = {
      items: [
        {
          id: "memory-row-1",
          scope: "session",
          operation: "write",
          key: "api_token",
          value: null,
          redactedValue: "[REDACTED]",
          reason: "Created during run",
          rollbackAllowed: true,
          createdAt: "2026-06-08T00:00:00Z",
          traceEventId: null,
        },
      ],
    };
    mockApiGet.mockResolvedValue({ data: memory });

    const query = useGetWorkspaceRunMemory({ runId: "run-1" });
    const result = await query.refetch();

    expect(mockQuery).toHaveBeenLastCalledWith(
      ["useGetWorkspaceRunMemory", "run-1"],
      expect.any(Function),
      expect.objectContaining({
        enabled: true,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/memory",
    );
    expect(result).toEqual(memory);
  });

  it("keeps workspace run memory disabled without a run id or when options disable it", () => {
    useGetWorkspaceRunMemory({ runId: undefined });

    expect(mockQuery).toHaveBeenLastCalledWith(
      ["useGetWorkspaceRunMemory", undefined],
      expect.any(Function),
      expect.objectContaining({
        enabled: false,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).not.toHaveBeenCalled();

    useGetWorkspaceRunMemory({ runId: "run-1" }, { enabled: false });

    expect(mockQuery).toHaveBeenLastCalledWith(
      ["useGetWorkspaceRunMemory", "run-1"],
      expect.any(Function),
      expect.objectContaining({
        enabled: false,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).not.toHaveBeenCalled();
  });

  it("rolls back workspace run memory with run and memory entry ids", async () => {
    const rolledBackEntry = {
      id: "memory-row-1",
      scope: "session",
      operation: "rollback",
      key: "api_token",
      value: null,
      redactedValue: "[REDACTED]",
      reason: "Remove incorrect token",
      rollbackAllowed: false,
      createdAt: "2026-06-08T00:10:00Z",
      traceEventId: "trace-event-1",
      rolledBack: true,
    };
    mockApiPost.mockResolvedValue({ data: rolledBackEntry });

    const mutation = usePostWorkspaceRunMemoryRollback();
    const result = await mutation.mutate({
      runId: "run-1",
      memoryEntryId: "memory-row-1",
      reason: "Remove incorrect token",
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/memory/memory-row-1/rollback",
      { reason: "Remove incorrect token" },
    );
    expect(mockApiPost.mock.calls[0][1].reason).toBeTruthy();
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunMemory", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunEvents", "run-1"],
    });
    expect(result).toEqual(rolledBackEntry);
  });

  it("downloads workspace run memory exports as sanitized JSON blobs with response headers", async () => {
    const blob = new Blob([JSON.stringify({ items: [] })], {
      type: "application/json",
    });
    const headers = {
      "content-disposition":
        "attachment; filename=workspace-run-run-1-memory.json",
    };
    mockApiGet.mockResolvedValue({ data: blob, headers });

    const mutation = useGetWorkspaceRunMemoryExport();
    const result = await mutation.mutate({ runId: "run-1" });

    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/memory/export",
      {
        params: { format: "json" },
        responseType: "blob",
      },
    );
    expect(result).toEqual({ data: blob, headers });
    expect(
      String(
        (result as unknown as { headers: Record<string, string> }).headers[
          "content-disposition"
        ],
      ),
    ).toContain("workspace-run-run-1-memory.json");
  });

  it("gets workspace run TopBar summary by run id", async () => {
    const summary = {
      id: "run-1",
      title: "TopBar run",
      status: "RUNNING",
      environment: "PROD",
      scope: "finance_ro",
      tenant: "tenant: acme",
      display: {},
      stages: [],
      metricsText: {
        step: "step 1/2",
        elapsed: "00:00:02",
        events: "∞ 7",
        p95: "p95 120ms",
        tokens: "tok 42",
        cost: "$ 0.001",
      },
      approvalSummary: { pendingCount: 0 },
      notificationSummary: {
        warningCount: 0,
        errorCount: 0,
        attentionCount: 0,
      },
    };
    mockApiGet.mockResolvedValue({ data: summary });

    const query = useGetWorkspaceRunTopBar({ runId: "run-1" });
    const result = await query.refetch();

    expect(mockQuery).toHaveBeenCalledWith(
      ["useGetWorkspaceRunTopBar", "run-1"],
      expect.any(Function),
      expect.objectContaining({
        enabled: true,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/topbar",
    );
    expect(result).toEqual(summary);
  });

  it("keeps workspace run TopBar summary disabled without a run id", () => {
    useGetWorkspaceRunTopBar({ runId: undefined });

    expect(mockQuery).toHaveBeenLastCalledWith(
      ["useGetWorkspaceRunTopBar", undefined],
      expect.any(Function),
      expect.objectContaining({
        enabled: false,
        refetchOnWindowFocus: false,
      }),
    );
    expect(mockApiGet).not.toHaveBeenCalled();
  });

  describe("workspace run detail tab hooks", () => {
    const hooks = [
      {
        hook: useGetWorkspaceRunTrace,
        key: "useGetWorkspaceRunTrace",
        endpoint: "/api/v1/workspace/runs/run-1/trace",
      },
      {
        hook: useGetWorkspaceRunTraceSummary,
        key: "useGetWorkspaceRunTraceSummary",
        endpoint: "/api/v1/workspace/runs/run-1/trace/summary",
      },
      {
        hook: useGetWorkspaceRunGuardrails,
        key: "useGetWorkspaceRunGuardrails",
        endpoint: "/api/v1/workspace/runs/run-1/guardrails",
      },
      {
        hook: useGetWorkspaceRunOps,
        key: "useGetWorkspaceRunOps",
        endpoint: "/api/v1/workspace/runs/run-1/ops",
      },
    ] as const;

    it.each(hooks)(
      "keeps $key disabled and does not request when options disable it",
      ({ hook, key }) => {
        hook({ runId: "run-1" }, { enabled: false });

        expect(mockQuery).toHaveBeenLastCalledWith(
          [key, "run-1"],
          expect.any(Function),
          expect.objectContaining({
            enabled: false,
            refetchOnWindowFocus: false,
          }),
        );
        expect(mockApiGet).not.toHaveBeenCalled();
      },
    );

    it.each(hooks)(
      "requests $key when enabled with a run id on the overview tab",
      async ({ hook, key, endpoint }) => {
        mockApiGet.mockResolvedValue({ data: {} });

        const query = hook({ runId: "run-1" }, { enabled: true });
        await query.refetch();

        expect(mockQuery).toHaveBeenLastCalledWith(
          [key, "run-1"],
          expect.any(Function),
          expect.objectContaining({
            enabled: true,
            refetchOnWindowFocus: false,
          }),
        );
        expect(mockApiGet).toHaveBeenCalledWith(endpoint);
      },
    );

    it.each(hooks)(
      "keeps $key disabled and does not request without a run id",
      ({ hook, key }) => {
        hook({ runId: undefined }, { enabled: true });

        expect(mockQuery).toHaveBeenLastCalledWith(
          [key, undefined],
          expect.any(Function),
          expect.objectContaining({
            enabled: false,
            refetchOnWindowFocus: false,
          }),
        );
        expect(mockApiGet).not.toHaveBeenCalled();
      },
    );

    it.each(hooks)("keeps the $key query key unchanged", ({ hook, key }) => {
      hook({ runId: "run-1" });

      expect(mockQuery).toHaveBeenLastCalledWith(
        [key, "run-1"],
        expect.any(Function),
        expect.objectContaining({
          enabled: true,
          refetchOnWindowFocus: false,
        }),
      );
    });
  });

  it("does not allow query options to enable TopBar summary without a run id", () => {
    useGetWorkspaceRunTopBar({ runId: undefined }, { enabled: true });

    expect(mockQuery).toHaveBeenLastCalledWith(
      ["useGetWorkspaceRunTopBar", undefined],
      expect.any(Function),
      expect.objectContaining({ enabled: false }),
    );
  });

  it("resolves workspace approvals with the schema-supported body and invalidates run caches", async () => {
    const resolvedApproval = {
      id: "approval-1",
      runId: "run-approval-1",
      title: "Review exception",
      description: "Confirm the exception before continuing",
      status: "APPROVED",
      recommendedAction: "approve",
      createdAt: "2026-06-08T00:00:00Z",
      resolvedAt: "2026-06-08T00:05:00Z",
      resolvedBy: "user-1",
      resolutionComment: "Looks good",
    };
    mockApiPost.mockResolvedValue({ data: resolvedApproval });

    const mutation = usePostWorkspaceApprovalResolve();
    const result = await mutation.mutate({
      approvalId: "approval-1",
      action: "approve",
      comment: "Looks good",
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/approvals/approval-1/resolve",
      { action: "approve", comment: "Looks good" },
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("payload");
    const mappedApproval = result as unknown as WorkspaceApprovalRequestRead;

    expect(mappedApproval).toEqual(resolvedApproval);
    expect(mappedApproval.runId).toBe("run-approval-1");
    expect(mappedApproval.status).toBe("APPROVED");
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-approval-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTopBar", "run-approval-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunEvents", "run-approval-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetSharedWorkspaceSessions"],
    });
  });

  it("posts shared workspace first-prompt promotion runs with only session id and title", async () => {
    const createdRun = {
      id: "run-1",
      sessionId: "session-1",
      status: "RUNNING",
      title: "Default Session",
    };
    mockApiPost.mockResolvedValue({ data: createdRun });

    const mutation = usePostCreateSharedWorkspaceRun();
    const result = await mutation.mutate({
      sourceFlowId: "source-flow-1",
      sessionId: "session-1",
      title: "Default Session",
      initialMessage: "Start run",
      files: ["file-1"],
      evidenceScopeId: "123e4567-e89b-12d3-a456-426614174000",
      evidence_scope_id: "123e4567-e89b-12d3-a456-426614174000",
      agentName: "finance_sql_agent",
      agent_name: "finance_sql_agent",
    } as Parameters<typeof mutation.mutate>[0] & {
      evidence_scope_id: string;
      agent_name: string;
    });

    const [requestUrl, requestBody, axiosConfig] = mockApiPost.mock.calls[0];
    expect(requestUrl).toContain("/workspace/shared/flows/source-flow-1/runs");
    expect(requestBody).toEqual({
      sessionId: "session-1",
      title: "Default Session",
    });
    expect(requestBody).not.toHaveProperty("initialMessage");
    expect(requestBody).not.toHaveProperty("files");
    expect(requestBody).not.toHaveProperty("evidenceScopeId");
    expect(requestBody).not.toHaveProperty("evidence_scope_id");
    expect(requestBody).not.toHaveProperty("agentName");
    expect(requestBody).not.toHaveProperty("agent_name");
    expect(requestBody).not.toHaveProperty("signal");
    expect(axiosConfig).toEqual({ signal: undefined });
    expect(mockApiPost).not.toHaveBeenCalledWith(
      "/api/v1/workspace/flows/source-flow-1/runs",
      expect.anything(),
    );
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetSharedWorkspaceSessions", "source-flow-1"],
    });
    expect(result).toEqual(createdRun);
  });

  it("forwards abort signals when creating shared workspace runs", async () => {
    const createdRun = {
      id: "run-2",
      sessionId: "session-2",
      status: "PENDING",
      title: "Abortable Session",
    };
    const controller = new AbortController();
    mockApiPost.mockResolvedValue({ data: createdRun });

    const mutation = usePostCreateSharedWorkspaceRun();
    const result = await mutation.mutate({
      sourceFlowId: "source-flow-2",
      sessionId: "session-2",
      title: "Abortable Session",
      signal: controller.signal,
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/shared/flows/source-flow-2/runs",
      {
        sessionId: "session-2",
        title: "Abortable Session",
      },
      { signal: controller.signal },
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("signal");
    expect(result).toEqual(createdRun);
  });

  it("passes shared create-run abort signals through the axios config only", async () => {
    const controller = new AbortController();
    mockApiPost.mockResolvedValue({
      data: {
        id: "run-config-signal",
        sessionId: "session-config-signal",
        status: "RUNNING",
        title: "Config signal session",
      },
    });

    const mutation = usePostCreateSharedWorkspaceRun();
    await mutation.mutate({
      sourceFlowId: "source-flow-config",
      sessionId: "session-config-signal",
      title: "Config signal session",
      initialMessage: "Signal belongs in config",
      signal: controller.signal,
    });

    const [, requestBody, axiosConfig] = mockApiPost.mock.calls[0];
    expect(requestBody).toEqual({
      sessionId: "session-config-signal",
      title: "Config signal session",
    });
    expect(requestBody).not.toHaveProperty("signal");
    expect(axiosConfig).toEqual({ signal: controller.signal });
  });

  it("passes workspace message abort signals through the axios config only", async () => {
    const controller = new AbortController();
    mockApiPost.mockResolvedValue({
      data: {
        id: "message-config-signal",
        sessionId: "session-1",
        timestamp: "2026-01-03T12:07:00Z",
        sender: "User",
        senderName: "User",
        text: "Signal belongs in config",
        files: [],
        error: false,
        edit: false,
        category: "message",
        contentBlocks: [],
      },
    });

    const mutation = usePostWorkspaceRunMessage();
    await mutation.mutate({
      runId: "run-config-signal",
      text: "Signal belongs in config",
      signal: controller.signal,
    });

    const [, requestBody, axiosConfig] = mockApiPost.mock.calls[0];
    expect(requestBody).toEqual({ text: "Signal belongs in config" });
    expect(requestBody).not.toHaveProperty("signal");
    expect(axiosConfig).toEqual({ signal: controller.signal });
  });

  it("branches a workspace run with only supported branch fields", async () => {
    const branchedRun = {
      id: "child-run-1",
      flowId: "flow-1",
      sessionId: "session-2",
      status: "PENDING",
      title: "Investigate branch",
      tenantId: "tenant-1",
      environment: "STAGING · us-west-2",
      scope: "workspace_ro",
      parentRunId: "run-1",
      createdAt: "2026-01-03T12:10:00Z",
      updatedAt: "2026-01-03T12:10:00Z",
      display: { statusText: "PENDING" },
      runDisplayId: "run · child",
      agentName: "branch_agent",
      agentPath: "branch_agent → responder",
      tenant: "tenant: finance",
      initiatedBy: "api-user@example.com",
    };
    mockApiPost.mockResolvedValue({ data: branchedRun });

    const mutation = usePostWorkspaceRunBranch();
    const result = await mutation.mutate({
      runId: "run-1",
      title: "Investigate branch",
      fromMessageId: "message-1",
      copyEvidenceScope: true,
      copyMemoryScope: false,
      copyToolChoices: true,
      initialMessage: "Continue from here",
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/branch",
      {
        title: "Investigate branch",
        fromMessageId: "message-1",
        copyEvidenceScope: true,
        copyMemoryScope: false,
        copyToolChoices: true,
        initialMessage: "Continue from here",
      },
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("runId");
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("selectedAgent");
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("evidenceScope");
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("memoryScope");
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunMessages", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "child-run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunMessages", "child-run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetSharedWorkspaceSessions"],
    });
    expect(result).toEqual(branchedRun);
    expect(result).not.toHaveProperty("stages");
    expect(result).not.toHaveProperty("events");
    expect(result).not.toHaveProperty("metrics");
  });

  it("cancels workspace runs with an optional reason and refreshes run data", async () => {
    const cancelledRun = {
      cancelled: true,
      eventId: "event-cancel-1",
      status: "FAILED",
      metadata: {
        cancelled: true,
        cancelled_at: "2026-01-03T12:20:00Z",
        cancel_reason: "User requested cancellation",
        cancelled_by: "api-user@example.com",
      },
      run: {
        id: "run-1",
        title: "Cancelled run",
        status: "FAILED",
      },
    };
    mockApiPost.mockResolvedValue({ data: cancelledRun });

    const mutation = usePostWorkspaceRunCancel();
    const result = await mutation.mutate({
      runId: "run-1",
      reason: "User requested cancellation",
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/cancel",
      { reason: "User requested cancellation" },
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("runId");
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTopBar", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetSharedWorkspaceSessions"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunMessages", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTrace", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTraceSummary", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunGuardrails", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunOps", "run-1"],
    });
    expect(result).toEqual(cancelledRun);
  });

  it("invalidates TopBar summary when cancel mutation settles after failure", async () => {
    const cancelError = new Error("Cancel failed");
    mockApiPost.mockRejectedValue(cancelError);

    const mutation = usePostWorkspaceRunCancel();
    await expect(mutation.mutate({ runId: "run-failed" })).rejects.toThrow(
      "Cancel failed",
    );

    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-failed"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTopBar", "run-failed"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetSharedWorkspaceSessions"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunMessages", "run-failed"],
    });
  });

  it("omits the cancel reason payload field when no reason is provided", async () => {
    mockApiPost.mockResolvedValue({
      data: {
        cancelled: true,
        eventId: "event-cancel-2",
        status: "FAILED",
        metadata: {
          cancelled: true,
          cancelled_at: "2026-01-03T12:25:00Z",
          cancelled_by: "api-user@example.com",
        },
        run: null,
      },
    });

    const mutation = usePostWorkspaceRunCancel();
    await mutation.mutate({ runId: "run-2" });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-2/cancel",
      {},
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("reason");
  });

  it("downloads workspace run exports as blobs with response headers", async () => {
    const blob = new Blob(["# Run export"], { type: "text/markdown" });
    const headers = { "content-disposition": "attachment; filename=run.md" };
    mockApiGet.mockResolvedValue({ data: blob, headers });

    const mutation = useGetWorkspaceRunExport();
    const result = await mutation.mutate({
      runId: "run-1",
      format: "markdown",
    });

    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/export",
      {
        params: { format: "markdown" },
        responseType: "blob",
      },
    );
    expect(result).toEqual({ data: blob, headers });
  });

  it("patches workspace runs with only supported run update fields", async () => {
    const patchedRun = {
      id: "run-1",
      flowId: "flow-1",
      sessionId: "session-1",
      status: "FAILED",
      title: "Renamed run",
      tenantId: "tenant-1",
      environment: "PROD · us-east-1",
      scope: "workspace_rw",
      parentRunId: null,
      createdAt: "2026-01-03T12:00:00Z",
      updatedAt: "2026-01-03T12:15:00Z",
      display: { statusText: "FAILED" },
      runDisplayId: "run · patched",
      agentName: "patched_agent",
      agentPath: "patched_agent → reviewer",
      tenant: "tenant: legal",
      initiatedBy: "reviewer@example.com",
    };
    mockApiPatch.mockResolvedValue({ data: patchedRun });

    const mutation = usePatchWorkspaceRun();
    const result = await mutation.mutate({
      runId: "run-1",
      title: "Renamed run",
      scopeLocked: true,
      pinned: true,
      metadata: { scopeLocked: true, pinned: true },
    });

    expect(mockApiPatch).toHaveBeenCalledWith("/api/v1/workspace/runs/run-1", {
      title: "Renamed run",
      scopeLocked: true,
      pinned: true,
      metadata: { scopeLocked: true, pinned: true },
    });
    expect(mockApiPatch.mock.calls[0][1]).not.toHaveProperty("runId");
    expect(mockApiPatch.mock.calls[0][1]).not.toHaveProperty("selectedAgent");
    expect(mockApiPatch.mock.calls[0][1]).not.toHaveProperty("evidenceScope");
    expect(mockApiPatch.mock.calls[0][1]).not.toHaveProperty("memoryScope");
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunMessages", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetSharedWorkspaceSessions"],
    });
    expect(result).toEqual(patchedRun);
    expect(result).not.toHaveProperty("metadataJson");
    expect(result).not.toHaveProperty("stages");
    expect(result).not.toHaveProperty("events");
  });

  it("includes agentName in workspace run messages when provided", async () => {
    const createdMessage = {
      id: "message-1",
      sessionId: "session-1",
      timestamp: "2026-01-03T12:00:00Z",
      actor: "user",
      sender: "User",
      senderName: "User",
      text: "Follow up",
      files: [],
      error: false,
      edit: false,
      category: "message",
      contentBlocks: [],
      executionMetadata: { runId: "run-1", runStatus: "RUNNING" },
    };
    mockApiPost.mockResolvedValue({ data: createdMessage });

    const mutation = usePostWorkspaceRunMessage();
    const result = await mutation.mutate({
      runId: "run-1",
      text: "Follow up",
      files: ["attachment-1"],
      evidenceScopeId: WORKSPACE_UUID_SCOPE_ID,
      agentName: "legal_agent",
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/messages",
      {
        text: "Follow up",
        files: ["attachment-1"],
        evidenceScopeId: WORKSPACE_UUID_SCOPE_ID,
        agentName: "legal_agent",
      },
      expect.objectContaining({ signal: undefined }),
    );
    expect(result).toEqual(createdMessage);
  });

  it("invalidates run guardrails after workspace run message stream success", async () => {
    const originalFetch = globalThis.fetch;
    const originalTextDecoder = globalThis.TextDecoder;
    globalThis.TextDecoder = TextDecoder as typeof globalThis.TextDecoder;
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      body: {
        getReader: () => ({
          read: jest.fn().mockResolvedValue({ done: true }),
          releaseLock: jest.fn(),
        }),
      },
    } as unknown as Response);
    globalThis.fetch = fetchMock;

    try {
      const mutation = usePostWorkspaceRunMessageStream();
      await mutation.mutate({
        runId: "run-1",
        text: "Stream follow up",
      });

      expect(mockInvalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunMessages", "run-1"],
      });
      expect(mockInvalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunDetail", "run-1"],
      });
      expect(mockInvalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunTopBar", "run-1"],
      });
      expect(mockInvalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunEvents", "run-1"],
      });
      expect(mockInvalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunGuardrails", "run-1"],
      });
    } finally {
      globalThis.fetch = originalFetch;
      globalThis.TextDecoder = originalTextDecoder;
    }
  });

  it("includes evidenceScopeId in workspace run message stream payloads", async () => {
    const originalFetch = globalThis.fetch;
    const originalTextDecoder = globalThis.TextDecoder;
    globalThis.TextDecoder = TextDecoder as typeof globalThis.TextDecoder;
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      body: {
        getReader: () => ({
          read: jest.fn().mockResolvedValue({ done: true }),
          releaseLock: jest.fn(),
        }),
      },
    } as unknown as Response);
    globalThis.fetch = fetchMock;

    try {
      await postWorkspaceRunMessageStream({
        runId: "run-1",
        text: "Stream follow up",
        files: ["attachment-1"],
        evidenceScopeId: WORKSPACE_UUID_SCOPE_ID,
        agentName: "legal_agent",
      });

      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/workspace/runs/run-1/messages/stream",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            text: "Stream follow up",
            files: ["attachment-1"],
            evidenceScopeId: WORKSPACE_UUID_SCOPE_ID,
            agentName: "legal_agent",
          }),
        }),
      );
    } finally {
      globalThis.fetch = originalFetch;
      globalThis.TextDecoder = originalTextDecoder;
    }
  });

  it("serializes AI session title generation in workspace run message stream payloads", async () => {
    const originalFetch = globalThis.fetch;
    const originalTextDecoder = globalThis.TextDecoder;
    globalThis.TextDecoder = TextDecoder as typeof globalThis.TextDecoder;
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      body: {
        getReader: () => ({
          read: jest.fn().mockResolvedValue({ done: true }),
          releaseLock: jest.fn(),
        }),
      },
    } as unknown as Response);
    globalThis.fetch = fetchMock;

    try {
      await postWorkspaceRunMessageStream({
        runId: "run-1",
        text: "Stream follow up",
        files: ["attachment-1"],
        sessionDisplayTitleGeneration: {
          enabled: true,
          provider: "OpenAI",
          name: "gpt-4.1",
        },
      });

      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/workspace/runs/run-1/messages/stream",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            text: "Stream follow up",
            files: ["attachment-1"],
            sessionDisplayTitleGeneration: {
              enabled: true,
              provider: "OpenAI",
              name: "gpt-4.1",
            },
          }),
        }),
      );
    } finally {
      globalThis.fetch = originalFetch;
      globalThis.TextDecoder = originalTextDecoder;
    }
  });

  it("omits evidenceScopeId from workspace run message stream payloads when the scope is not UUID-backed", async () => {
    const originalFetch = globalThis.fetch;
    const originalTextDecoder = globalThis.TextDecoder;
    globalThis.TextDecoder = TextDecoder as typeof globalThis.TextDecoder;
    const fetchMock = jest.fn().mockResolvedValue({
      ok: true,
      body: {
        getReader: () => ({
          read: jest.fn().mockResolvedValue({ done: true }),
          releaseLock: jest.fn(),
        }),
      },
    } as unknown as Response);
    globalThis.fetch = fetchMock;

    try {
      await postWorkspaceRunMessageStream({
        runId: "run-1",
        text: "Stream follow up",
        files: ["attachment-1"],
        evidenceScopeId: "finance_curated",
        agentName: "legal_agent",
      });

      expect(fetchMock).toHaveBeenCalledWith(
        "/api/v1/workspace/runs/run-1/messages/stream",
        expect.objectContaining({
          method: "POST",
          body: JSON.stringify({
            text: "Stream follow up",
            files: ["attachment-1"],
            agentName: "legal_agent",
          }),
        }),
      );
      expect(JSON.parse(fetchMock.mock.calls[0][1].body)).not.toHaveProperty(
        "evidenceScopeId",
      );
    } finally {
      globalThis.fetch = originalFetch;
      globalThis.TextDecoder = originalTextDecoder;
    }
  });

  it("omits agent name from workspace run messages when no agent is selected", async () => {
    mockApiPost.mockResolvedValue({
      data: {
        id: "message-2",
        sessionId: "session-1",
        timestamp: "2026-01-03T12:05:00Z",
        sender: "User",
        senderName: "User",
        text: "Follow up without agent",
        files: [],
        error: false,
        edit: false,
        category: "message",
        contentBlocks: [],
      },
    });

    const mutation = usePostWorkspaceRunMessage();
    await mutation.mutate({
      runId: "run-1",
      text: "Follow up without agent",
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/messages",
      {
        text: "Follow up without agent",
      },
      expect.objectContaining({ signal: undefined }),
    );
  });

  it("forwards abort signals when posting workspace run messages", async () => {
    const controller = new AbortController();
    mockApiPost.mockResolvedValue({
      data: {
        id: "message-3",
        sessionId: "session-1",
        timestamp: "2026-01-03T12:06:00Z",
        sender: "User",
        senderName: "User",
        text: "Abortable follow up",
        files: [],
        error: false,
        edit: false,
        category: "message",
        contentBlocks: [],
      },
    });

    const mutation = usePostWorkspaceRunMessage();
    await mutation.mutate({
      runId: "run-1",
      text: "Abortable follow up",
      signal: controller.signal,
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/messages",
      {
        text: "Abortable follow up",
      },
      { signal: controller.signal },
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("signal");
  });

  it("posts workspace run attachments as FormData using the file field", async () => {
    const createdAttachment = {
      id: "attachment-1",
      filename: "receipt.pdf",
      mimeType: "application/pdf",
      sizeBytes: 9,
      createdAt: "2026-01-03T12:00:00Z",
    };
    const file = new File(["pdf-bytes"], "receipt.pdf", {
      type: "application/pdf",
    });
    mockApiPost.mockResolvedValue({ data: createdAttachment });

    const mutation = usePostWorkspaceRunAttachment();
    const result = await mutation.mutate({
      runId: "run-1",
      file,
      purpose: "receipt",
      evidenceScopeId: WORKSPACE_UUID_SCOPE_ID,
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/workspace/runs/run-1/attachments",
      expect.any(FormData),
    );

    const formData = mockApiPost.mock.calls[0][1] as FormData;
    expect(formData.get("file")).toBe(file);
    expect(formData.get("purpose")).toBe("receipt");
    expect(formData.get("evidence_scope_id")).toBe(WORKSPACE_UUID_SCOPE_ID);
    expect(formData.get("evidenceScopeId")).toBeNull();
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-1"],
    });
    expect(mockInvalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunMessages", "run-1"],
    });
    expect(result).toEqual(createdAttachment);
  });

  it("returns only safe workspace attachment metadata", async () => {
    const createdAttachment = {
      id: "attachment-safe",
      filename: "notes.txt",
      mimeType: "text/plain",
      sizeBytes: 5,
      createdAt: "2026-01-03T12:00:00Z",
      uri: "/srv/langflow/private/notes.txt",
      serverPath: "/srv/langflow/private/notes.txt",
    };
    const file = new File(["notes"], "notes.txt", { type: "text/plain" });
    mockApiPost.mockResolvedValue({ data: createdAttachment });

    const mutation = usePostWorkspaceRunAttachment();
    const result = await mutation.mutate({ runId: "run-1", file });

    expect(result).toEqual({
      id: "attachment-safe",
      filename: "notes.txt",
      mimeType: "text/plain",
      sizeBytes: 5,
      createdAt: "2026-01-03T12:00:00Z",
      uri: "/srv/langflow/private/notes.txt",
      filePath: "/srv/langflow/private/notes.txt",
    });
    expect(result).not.toHaveProperty("serverPath");
  });

  it("does not append evidence_scope_id for non-UUID attachment scope values", async () => {
    const createdAttachment = {
      id: "attachment-2",
      filename: "notes.txt",
      mimeType: "text/plain",
      sizeBytes: 5,
      createdAt: "2026-01-03T12:00:00Z",
    };
    const file = new File(["notes"], "notes.txt", { type: "text/plain" });
    mockApiPost.mockResolvedValue({ data: createdAttachment });

    const mutation = usePostWorkspaceRunAttachment();
    await mutation.mutate({
      runId: "run-2",
      file,
      evidenceScopeId: "finance_curated",
    });

    const formData = mockApiPost.mock.calls[0][1] as FormData;
    expect(formData.get("file")).toBe(file);
    expect(formData.get("evidence_scope_id")).toBeNull();
    expect(formData.get("evidenceScopeId")).toBeNull();
  });

  it("patches shared workspace session names on the source flow", async () => {
    const renamedSession = { id: "session-1", title: "Renamed" };
    mockApiPatch.mockResolvedValue({ data: renamedSession });

    const mutation = usePatchRenameSharedWorkspaceSession();
    const result = await mutation.mutate({
      sourceFlowId: "source-flow-1",
      sessionId: "session-1",
      title: "Renamed",
    });

    expect(mockApiPatch).toHaveBeenCalledWith(
      "/api/v1/workspace/shared/flows/source-flow-1/sessions/session-1",
      { title: "Renamed" },
    );
    expect(mockApiPatch).not.toHaveBeenCalledWith(
      "/api/v1/workspace/flows/source-flow-1/sessions/session-1",
      expect.anything(),
    );
    expect(result).toEqual(renamedSession);
  });

  it("deletes shared workspace sessions from the source flow", async () => {
    mockApiDelete.mockResolvedValue({});

    const mutation = useDeleteSharedWorkspaceSession();
    await mutation.mutate({
      sourceFlowId: "source-flow-1",
      sessionId: "session-1",
    });

    expect(mockApiDelete).toHaveBeenCalledWith(
      "/api/v1/workspace/shared/flows/source-flow-1/sessions/session-1",
    );
    expect(mockApiDelete).not.toHaveBeenCalledWith(
      "/api/v1/workspace/flows/source-flow-1/sessions/session-1",
    );
  });

  it("forwards shared API gate failures without calling owner workspace endpoints", async () => {
    const authError = { response: { status: 401 } };
    mockApiGet.mockRejectedValue(authError);

    const query = useGetSharedWorkspaceSessions({
      sourceFlowId: "source-flow-1",
    });

    await expect(query.refetch()).rejects.toEqual(authError);
    expect(mockApiGet).toHaveBeenCalledWith(
      "/api/v1/workspace/shared/flows/source-flow-1/sessions",
      { params: {} },
    );
    expect(mockApiPost).not.toHaveBeenCalled();
    expect(mockApiPatch).not.toHaveBeenCalled();
    expect(mockApiDelete).not.toHaveBeenCalled();
  });
});
