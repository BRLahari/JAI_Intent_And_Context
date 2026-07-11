import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { WorkspaceRunMessageRead } from "@/controllers/API/queries/workspace/use-get-run-messages";
import type { WorkspaceRunMessageResponse } from "@/controllers/API/queries/workspace/use-post-run-message";
import type { ConversationMessage } from "@/features/conversation/contracts/conversationTypes";

type WorkspaceTestMessage = Omit<
  WorkspaceRunMessageRead,
  "files" | "properties" | "sessionMetadata"
> &
  ConversationMessage;

import { TEST_SNOWFLAKE_TOOL_CARD } from "../__fixtures__/diagnosticFixtures";
import AgentWorkspacePage from "../index";

jest.mock("@/components/core/sanitizedMarkdown", () => ({
  SanitizedMarkdown: ({ chatMessage }: { chatMessage: string }) => (
    <div>{chatMessage}</div>
  ),
}));

jest.mock("@/components/core/chatComponents/ContentBlockDisplay", () => ({
  ContentBlockDisplay: ({ contentBlocks }: { contentBlocks: unknown[] }) => (
    <div data-testid="content-block-display">{contentBlocks.length}</div>
  ),
}));

jest.mock("@/features/conversation/hooks/useConversationMessages", () => ({
  useConversationMessages: ({
    selectedSessionId,
  }: {
    selectedSessionId?: string;
  }) => {
    mockConversationHookSelectedSessionIds.push(selectedSessionId);
    const { useSyncExternalStore } = require("react");
    useSyncExternalStore(
      mockSubscribeConversationMessages,
      mockGetConversationSnapshot,
      mockGetConversationSnapshot,
    );
    const messages = selectedSessionId
      ? mockConversationMessages.filter(
          (message) => message.sessionId === selectedSessionId,
        )
      : mockConversationMessages;
    return {
      messages,
      data: messages,
      isLoading: false,
      isFetching: false,
      error: mockConversationMessagesError,
      refetch: jest.fn(),
      selectedSessionId,
      identity: {
        virtualFlowId: "default-session",
        defaultSessionId: "default-session",
        defaultSessionTitle: "Default Session",
        sourceFlowId: "flow-1",
        identityKey: "client-id",
        identityMode: "client",
        isAuthenticatedUser: false,
      },
    };
  },
}));

const mockConversationMessages: ConversationMessage[] = [];
let mockConversationMessagesError: Error | null = null;
let mockConversationMessagesVersion = 0;
const mockConversationHookSelectedSessionIds: Array<string | undefined> = [];
const mockConversationMessageListeners = new Set<() => void>();
const mockSubscribeConversationMessages = (listener: () => void) => {
  mockConversationMessageListeners.add(listener);
  return () => mockConversationMessageListeners.delete(listener);
};
const mockGetConversationSnapshot = () => mockConversationMessagesVersion;
const mockEmitConversationMessages = () => {
  mockConversationMessagesVersion += 1;
  for (const listener of mockConversationMessageListeners) {
    listener();
  }
};

const setMockConversationMessages = (messages: ConversationMessage[]) => {
  mockConversationMessages.length = 0;
  mockConversationMessages.push(...messages);
  act(() => {
    mockEmitConversationMessages();
  });
};

const isConversationQueryKey = (
  filters: { queryKey?: unknown[] } | undefined,
) => filters?.queryKey?.[0] === "useConversationMessages";

const getMockConversationQueryData = (queryKey: unknown[]) => {
  if (queryKey[0] !== "useConversationMessages") {
    return undefined;
  }

  const sessionId = typeof queryKey[2] === "string" ? queryKey[2] : undefined;
  return sessionId
    ? mockConversationMessages.filter(
        (message) => message.sessionId === sessionId,
      )
    : [...mockConversationMessages];
};

const applyMockConversationQueryUpdate = (
  filters: { queryKey?: unknown[] } | undefined,
  updater: unknown,
) => {
  if (!isConversationQueryKey(filters)) {
    return { handled: false, value: undefined };
  }

  const sessionId =
    typeof filters?.queryKey?.[2] === "string"
      ? filters.queryKey[2]
      : undefined;
  const currentMessages = sessionId
    ? mockConversationMessages.filter(
        (message) => message.sessionId === sessionId,
      )
    : [...mockConversationMessages];
  const nextMessages =
    typeof updater === "function"
      ? (
          updater as (
            messages: ConversationMessage[],
          ) => ConversationMessage[] | undefined
        )(currentMessages)
      : updater;

  if (nextMessages === undefined) {
    return { handled: true, value: undefined };
  }

  if (Array.isArray(nextMessages)) {
    if (sessionId) {
      const otherSessionMessages = mockConversationMessages.filter(
        (message) => message.sessionId !== sessionId,
      );
      mockConversationMessages.length = 0;
      mockConversationMessages.push(...otherSessionMessages, ...nextMessages);
    } else {
      mockConversationMessages.length = 0;
      mockConversationMessages.push(...nextMessages);
    }
    mockEmitConversationMessages();
  }

  return { handled: true, value: nextMessages };
};

const mockNavigate = jest.fn();
const mockSetCurrentFlow = jest.fn();
const mockSetClientId = jest.fn();
const mockSetErrorData = jest.fn();
const mockSetSuccessData = jest.fn();
const mockGetFlow = jest.fn();
const mockCreateOwnerPrivateWorkspaceRun = jest.fn();
const mockCreateSharedWorkspaceRun = jest.fn();
const mockSendWorkspaceRunMessage = jest.fn();
const mockStreamWorkspaceRunMessage = jest.fn();
const mockCancelWorkspaceRun = jest.fn();
let mockIsCreatingSharedWorkspaceRun = false;
let mockIsSendingWorkspaceRunMessage = false;
let mockIsCancelingWorkspaceRun = false;
let mockIsUpdatingRun = false;
let mockDeselectSessionOnSidebarRender = false;
const mockBranchWorkspaceRun = jest.fn();
const mockExportWorkspaceRun = jest.fn();
const mockRollbackWorkspaceRunMemory = jest.fn();
const mockExportWorkspaceRunMemory = jest.fn();
const mockPatchWorkspaceRun = jest.fn();
const mockResolveWorkspaceApproval = jest.fn();
const mockRenameSharedWorkspaceSession = jest.fn();
const mockDeleteSharedWorkspaceSession = jest.fn();
const mockGetSharedWorkspaceSessions = jest.fn();
const mockRefetchWorkspaceRunMessages = jest.fn();
let mockSharedWorkspaceSessionsQueryState: {
  isFetching?: boolean;
  error?: Error | null;
} = {};
const mockUseGetWorkspaceRunDetail = jest.fn();
const mockRefetchWorkspaceRunDetail = jest.fn();
const mockUseGetWorkspaceRunTopBar = jest.fn();
const mockRefetchWorkspaceRunTopBar = jest.fn();
const mockUseGetWorkspaceRunMessages = jest.fn();
const mockUseGetWorkspaceRunGuardrails = jest.fn();
const mockUseGetWorkspaceRunEvidence = jest.fn();
const mockUseGetWorkspaceRunEvents = jest.fn();
const mockUseGetWorkspaceRunTraceSummary = jest.fn();
const mockUseGetWorkspaceRunTrace = jest.fn();
const mockUseGetWorkspaceRunMemory = jest.fn();
const mockUseGetWorkspaceRunOps = jest.fn();
const mockUseGetWorkspaceUserUsageWindow = jest.fn();
const mockUseGetWorkspaceEvidenceScopes = jest.fn();
const mockUploadWorkspaceRunAttachment = jest.fn();
const mockRefetchWorkspaceRunGuardrails = jest.fn();
const mockRefetchWorkspaceRunEvidence = jest.fn();
const mockRefetchWorkspaceRunEvents = jest.fn();
const mockRefetchWorkspaceRunTraceSummary = jest.fn();
const mockRefetchWorkspaceRunTrace = jest.fn();
const mockRefetchWorkspaceRunMemory = jest.fn();
const mockRefetchWorkspaceRunOps = jest.fn();
let mockRouteParams = { id: "flow-1" };
const mockUsePostCreateOwnerPrivateWorkspaceRun: jest.Mock = jest.fn(() => ({
  mutateAsync: mockCreateOwnerPrivateWorkspaceRun,
}));
const mockUsePostCreateSharedWorkspaceRun: jest.Mock = jest.fn(() => ({
  mutateAsync: mockCreateSharedWorkspaceRun,
  isPending: mockIsCreatingSharedWorkspaceRun,
}));
const mockUseGetSharedWorkspaceSessions: jest.Mock = jest.fn(() => ({
  refetch: mockGetSharedWorkspaceSessions,
  isFetching: false,
  error: null,
  ...mockSharedWorkspaceSessionsQueryState,
}));
const mockGetCookie = jest.fn();
const mockSetCookie = jest.fn();
const mockQueryClient = {
  getQueryData: jest.fn(),
  invalidateQueries: jest.fn(),
  refetchQueries: jest.fn(),
  setQueriesData: jest.fn(),
  setQueryData: jest.fn(),
};

const mockGetInputsAndOutputs = jest.fn();
let capturedAnchorDownloads: string[] = [];
const originalDocumentTitle = document.title;

type MockEventSourceListener = (event: MessageEvent) => void;

class MockEventSource {
  static instances: MockEventSource[] = [];
  static constructedUrls: string[] = [];

  onopen: ((event: Event) => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onerror: ((event: Event) => void) | null = null;
  closeCalls = 0;
  readonly listeners = new Map<string, MockEventSourceListener[]>();
  readonly url: string;

  constructor(url: string | URL) {
    this.url = String(url);
    MockEventSource.instances.push(this);
    MockEventSource.constructedUrls.push(this.url);
  }

  addEventListener(type: string, listener: MockEventSourceListener) {
    const listeners = this.listeners.get(type) ?? [];
    listeners.push(listener);
    this.listeners.set(type, listeners);
  }

  removeEventListener(type: string, listener: MockEventSourceListener) {
    const listeners = this.listeners.get(type) ?? [];
    this.listeners.set(
      type,
      listeners.filter((item) => item !== listener),
    );
  }

  close() {
    this.closeCalls += 1;
  }

  emitOpen() {
    this.onopen?.(new Event("open"));
  }

  emitError() {
    this.onerror?.(new Event("error"));
  }

  emitMessage(data: string | Record<string, unknown>, type = "message") {
    const event = {
      data: typeof data === "string" ? data : JSON.stringify(data),
      lastEventId: "event-1",
      type,
    } as MessageEvent;

    if (type === "message") {
      this.onmessage?.(event);
    }

    for (const listener of this.listeners.get(type) ?? []) {
      listener(event);
    }
  }
}

const resetMockEventSource = () => {
  for (const instance of MockEventSource.instances) {
    instance.close();
    instance.listeners.clear();
    instance.onopen = null;
    instance.onmessage = null;
    instance.onerror = null;
  }
  MockEventSource.instances = [];
  MockEventSource.constructedUrls = [];
};

const installMockEventSource = () => {
  resetMockEventSource();

  Object.defineProperty(globalThis, "EventSource", {
    configurable: true,
    writable: true,
    value: MockEventSource,
  });
  Object.defineProperty(window, "EventSource", {
    configurable: true,
    writable: true,
    value: MockEventSource,
  });
};

const getActiveMockEventSource = async () => {
  await waitFor(() => expect(MockEventSource.instances).toHaveLength(1));
  return MockEventSource.instances[0];
};

const emitWorkspaceStreamEvent = async (
  source: MockEventSource,
  type: string,
  payload: Record<string, unknown>,
) => {
  await act(async () => {
    source.emitMessage(
      {
        type,
        runId: payload.runId,
        payload,
      },
      type,
    );
  });
};

jest.mock("@tanstack/react-query", () => ({
  ...jest.requireActual("@tanstack/react-query"),
  useQueryClient: () => mockQueryClient,
}));

jest.mock("react-router-dom", () => ({
  ...jest.requireActual("react-router-dom"),
  useParams: () => mockRouteParams,
}));

jest.mock("uuid", () => {
  const v5 = () => "default-session";
  v5.DNS = "dns-namespace";

  return {
    v4: () => "generated-client-id",
    v5,
  };
});

jest.mock("../components/RunSidebar", () => {
  const React = jest.requireActual("react");
  const actual = jest.requireActual("../components/RunSidebar");

  return {
    ...actual,
    RunSidebar: (props: { onSelectSession?: (sessionId: string) => void }) => {
      React.useEffect(() => {
        if (mockDeselectSessionOnSidebarRender) {
          props.onSelectSession?.("missing-session");
        }
      }, [props.onSelectSession]);

      return <actual.RunSidebar {...props} />;
    },
  };
});

jest.mock("@/alerts/displayArea", () => () => <div>Alerts</div>);

jest.mock("@/controllers/API/queries/config/use-get-config", () => ({
  useGetConfig: () => ({}),
}));

jest.mock(
  "@/controllers/API/queries/workspace/use-get-evidence-scopes",
  () => ({
    useGetWorkspaceEvidenceScopes: (params: unknown, options?: unknown) =>
      mockUseGetWorkspaceEvidenceScopes(params, options),
  }),
);

jest.mock(
  "@/controllers/API/queries/workspace/use-post-run-attachment",
  () => ({
    usePostWorkspaceRunAttachment: () => ({
      mutate: mockUploadWorkspaceRunAttachment,
    }),
  }),
);

jest.mock("@/controllers/API/queries/flows/use-get-flow", () => ({
  useGetFlow: () => ({ mutateAsync: mockGetFlow }),
}));

jest.mock("@/controllers/API/queries/workspace", () => ({
  useDeleteSharedWorkspaceSession: () => ({
    mutateAsync: mockDeleteSharedWorkspaceSession,
  }),
  useGetSharedWorkspaceSessions: (params: unknown, options?: unknown) =>
    mockUseGetSharedWorkspaceSessions(params, options),
  useGetWorkspaceRunDetail: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunDetail(params, options),
  useGetWorkspaceRunTopBar: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunTopBar(params, options),
  useGetWorkspaceRunMessages: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunMessages(params, options),
  useGetWorkspaceRunGuardrails: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunGuardrails(params, options),
  useGetWorkspaceRunEvidence: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunEvidence(params, options),
  useGetWorkspaceRunEvents: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunEvents(params, options),
  useGetWorkspaceRunTraceSummary: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunTraceSummary(params, options),
  useGetWorkspaceRunTrace: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunTrace(params, options),
  useGetWorkspaceRunMemory: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunMemory(params, options),
  useGetWorkspaceRunOps: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceRunOps(params, options),
  useGetWorkspaceUserUsageWindow: (params: unknown, options?: unknown) =>
    mockUseGetWorkspaceUserUsageWindow(params, options),
  usePatchRenameSharedWorkspaceSession: () => ({
    mutateAsync: mockRenameSharedWorkspaceSession,
  }),
  usePostCreateSharedWorkspaceRun: (options?: unknown) =>
    mockUsePostCreateSharedWorkspaceRun(options),
  usePostWorkspaceRunMessage: () => ({
    mutateAsync: mockSendWorkspaceRunMessage,
    isPending: false,
  }),
  usePostWorkspaceRunMessageStream: () => ({
    mutateAsync: mockStreamWorkspaceRunMessage,
    isPending: mockIsSendingWorkspaceRunMessage,
  }),
  usePostWorkspaceRunCancel: () => ({
    mutateAsync: mockCancelWorkspaceRun,
    isPending: mockIsCancelingWorkspaceRun,
  }),
  usePostWorkspaceRunBranch: () => ({
    mutateAsync: mockBranchWorkspaceRun,
    isPending: false,
  }),
  useGetWorkspaceRunExport: () => ({
    mutateAsync: mockExportWorkspaceRun,
    isPending: false,
  }),
  usePostWorkspaceRunMemoryRollback: () => {
    const React = jest.requireActual("react");
    const [isPending, setIsPending] = React.useState(false);

    return {
      mutateAsync: async (payload: unknown) => {
        setIsPending(true);
        try {
          return await mockRollbackWorkspaceRunMemory(payload);
        } finally {
          setIsPending(false);
        }
      },
      isPending,
    };
  },
  useGetWorkspaceRunMemoryExport: () => {
    const React = jest.requireActual("react");
    const [isPending, setIsPending] = React.useState(false);

    return {
      mutateAsync: async (payload: unknown) => {
        setIsPending(true);
        try {
          return await mockExportWorkspaceRunMemory(payload);
        } finally {
          setIsPending(false);
        }
      },
      isPending,
    };
  },
  usePatchWorkspaceRun: () => ({
    mutateAsync: mockPatchWorkspaceRun,
    isPending: mockIsUpdatingRun,
  }),
  usePostWorkspaceApprovalResolve: () => ({
    mutateAsync: mockResolveWorkspaceApproval,
    isPending: false,
  }),
  usePostCreateWorkspaceRun: (options?: unknown) =>
    mockUsePostCreateOwnerPrivateWorkspaceRun(options),
}));

jest.mock("@/customization/hooks/use-custom-navigate", () => ({
  useCustomNavigate: () => mockNavigate,
}));

jest.mock("@/customization/components/custom-AccountMenu", () => ({
  __esModule: true,
  default: () => (
    <button data-testid="user_menu_button" type="button">
      Account menu
    </button>
  ),
}));

jest.mock("@/stores/flowsManagerStore", () => ({
  __esModule: true,
  default: (
    selector: (state: { setCurrentFlow: typeof mockSetCurrentFlow }) => unknown,
  ) =>
    selector({
      setCurrentFlow: mockSetCurrentFlow,
    }),
}));

jest.mock("@/stores/utilityStore", () => ({
  useUtilityStore: (
    selector: (state: { setClientId: typeof mockSetClientId }) => unknown,
  ) =>
    selector({
      setClientId: mockSetClientId,
    }),
}));

jest.mock("@/stores/alertStore", () => ({
  __esModule: true,
  default: (
    selector: (state: {
      setErrorData: typeof mockSetErrorData;
      setSuccessData: typeof mockSetSuccessData;
    }) => unknown,
  ) =>
    selector({
      setErrorData: mockSetErrorData,
      setSuccessData: mockSetSuccessData,
    }),
}));

jest.mock("@/utils/storeUtils", () => ({
  getInputsAndOutputs: (...args: unknown[]) => mockGetInputsAndOutputs(...args),
}));

jest.mock("@/utils/utils", () => ({
  cn: (...classes: Array<string | false | null | undefined>) =>
    classes.filter(Boolean).join(" "),
  getCookie: (...args: unknown[]) => mockGetCookie(...args),
  setCookie: (...args: unknown[]) => mockSetCookie(...args),
}));

const getDefaultWorkspaceRunDetailOverrides = (runId: string) => {
  const overridesByRunId: Record<string, Record<string, unknown>> = {
    "run-persisted-a": { title: "Persisted run A" },
    "run-persisted-b": { title: "Persisted run B" },
    "run-persisted-1": { title: "Persisted shared session" },
    "run-default-1": { title: "Default Session" },
    "run-child-1": {
      title: "Branch of Default Session",
      status: "PENDING",
      display: { statusText: "PENDING" },
    },
  };
  const overrides = overridesByRunId[runId];

  return overrides
    ? {
        ...overrides,
        display: {
          ...(typeof overrides.display === "object" &&
          overrides.display !== null
            ? overrides.display
            : {}),
          runHeaderChipValues: {
            runId,
            path: "Revenue agent → responder",
          },
        },
      }
    : {};
};

const buildWorkspaceRunMessage = (
  overrides: Partial<WorkspaceTestMessage> = {},
): WorkspaceTestMessage => ({
  id: "message-1",
  sessionId: "default-session",
  timestamp: "2026-01-03T12:03:00Z",
  actor: "user",
  role: "user",
  sender: "User",
  senderName: "User",
  text: "Message from messages hook",
  files: [],
  error: false,
  edit: false,
  category: "message",
  contentBlocks: [],
  ...overrides,
});

const buildWorkspaceRunDetail = (overrides: Record<string, unknown> = {}) => ({
  id: "run-created-1",
  title: "API workspace run detail",
  status: "RUNNING",
  runDisplayId: "run · api-detail",
  agentName: "api_detail_agent",
  agentPath: "api_detail_agent → responder",
  environment: "STAGING · us-west-2",
  scope: "workspace_ro",
  tenant: "tenant: api",
  createdAt: "2026-01-03T12:00:00Z",
  startedAt: "2026-01-03T12:00:00Z",
  initiatedBy: "api-user@example.com",
  currentStep: 1,
  totalSteps: 2,
  display: {
    runHeaderChipValues: {
      runId: "run · api-detail",
      path: "api_detail_agent → responder",
    },
  },
  stages: [{ id: "stage-api-1", label: "Plan", status: "ACTIVE" }],
  plan: [
    { id: "plan-api-1", index: 1, label: "Use API detail", status: "ACTIVE" },
  ],
  toolChoices: [
    {
      id: "tool-api-1",
      name: "api.detail_tool",
      reason: "Returned by detail endpoint",
      score: 0.9,
      selected: true,
    },
  ],
  events: [
    {
      id: "event-api-1",
      timestamp: "2026-01-03T12:00:00Z",
      actor: "user",
      summary: "Prompt returned by API detail",
    },
  ],
  metrics: [],
  approval: {},
  uncertainty: {},
  evidence: {},
  guardrails: {},
  trace: {},
  guardrailChecks: [],
  guardrailEvents: [],
  evidenceSources: [],
  traceEvents: [],
  memoryLedger: [],
  opsEvalMetrics: [],
  latencySamples: [],
  ...overrides,
});

const publicFlow = {
  id: "flow-1",
  name: "Public Flow",
  access_type: "PUBLIC",
  data: {
    nodes: [
      {
        id: "in-1",
        data: { type: "ChatInput", node: { template: {} } },
      },
      {
        id: "out-1",
        data: { type: "ChatOutput", node: { template: {} } },
      },
    ],
  },
};

const buildSharedSession = (
  id: string,
  title: string,
  overrides: Record<string, unknown> = {},
) => ({
  id,
  title,
  hasMessages: true,
  runId: `run-${id}`,
  status: "RUNNING",
  agentName: "Revenue agent",
  updatedAt: "2026-01-03T12:00:00Z",
  timeLabel: "2m",
  isDefault: false,
  ...overrides,
});

const buildSharedSessionsResponse = (
  items: Array<Record<string, unknown>>,
  nextCursor: string | null = null,
) => ({
  data: { items, nextCursor },
});

const createDeferred = <T,>() => {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((promiseResolve, promiseReject) => {
    resolve = promiseResolve;
    reject = promiseReject;
  });
  return { promise, resolve, reject };
};

const createAbortError = () => {
  const error = new Error("Request aborted");
  error.name = "AbortError";
  return error;
};

const findSessionButton = async (title: string) => {
  let session: HTMLElement | undefined;
  await waitFor(() => {
    session = screen
      .getAllByTestId("workspace-session-item")
      .find((item) => within(item).queryByText(title));
    expect(session).toBeDefined();
  });
  return session!;
};

const getSessionButton = (title: string) => {
  const session = screen
    .getAllByTestId("workspace-session-item")
    .find((item) => within(item).queryByText(title));
  if (!session) throw new Error(`Session ${title} not found`);
  return session;
};

const mockNavigatorPlatform = (platform: string) => {
  const originalDescriptor = Object.getOwnPropertyDescriptor(
    window.navigator,
    "platform",
  );

  Object.defineProperty(window.navigator, "platform", {
    configurable: true,
    value: platform,
  });

  return () => {
    if (originalDescriptor) {
      Object.defineProperty(window.navigator, "platform", originalDescriptor);
      return;
    }

    delete (window.navigator as unknown as { platform?: string }).platform;
  };
};

const querySessionButton = (title: string) =>
  screen
    .queryAllByTestId("workspace-session-item")
    .find((item) => within(item).queryByText(title));

const bindDefaultSessionToWorkspaceRun = async () => {
  await findSessionButton("Default Session");
  const textarea = screen.getByRole("textbox", {
    name: "Continue run prompt",
  });
  fireEvent.change(textarea, { target: { value: "Start workspace run" } });
  fireEvent.click(screen.getByRole("button", { name: /send/i }));
  await waitFor(() => {
    expect(getSessionButton("Default Session")).toHaveAttribute(
      "data-run-id",
      "run-created-1",
    );
  });
  return screen.findByTestId("workspace-run-detail");
};

const openWorkspaceComposerToolsMenu = () => {
  fireEvent.click(screen.getByTestId("workspace-composer-tools-button"));
  return screen.getByTestId("workspace-composer-tools-menu");
};

const uploadComposerFile = async (fileName = "workspace-evidence.csv") => {
  const file = new File(["evidence"], fileName, { type: "text/csv" });
  openWorkspaceComposerToolsMenu();
  fireEvent.click(screen.getByTestId("workspace-tools-attach-files"));
  fireEvent.change(screen.getByTestId("workspace-attachment-input"), {
    target: { files: [file] },
  });
  await screen.findByText(new RegExp(fileName));
  return `flow/${fileName}`;
};

const setupPersistedWorkspaceSession = async (
  status:
    | "PENDING"
    | "RUNNING"
    | "BLOCKED"
    | "COMPLETED"
    | "FAILED" = "RUNNING",
  detailOverrides: Record<string, unknown> = {},
) => {
  mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
    data: {
      items: [
        {
          id: "123e4567-e89b-12d3-a456-426614174000",
          scope: "finance_curated",
          label: "Finance curated",
          tenantId: null,
          runCount: 2,
          disabled: false,
        },
        {
          scope: "run_derived_context",
          label: "Run-derived context",
          tenantId: null,
          runCount: 1,
          disabled: true,
          disabledReason:
            "This evidence scope cannot be selected because it has no persisted UUID id.",
        },
      ],
    },
    isLoading: false,
  });
  mockUseGetWorkspaceRunDetail.mockImplementation(
    (params: { runId?: string }, options?: { enabled?: boolean }) => ({
      data:
        params.runId === "run-persisted-1" && options?.enabled !== false
          ? buildWorkspaceRunDetail({
              id: "run-persisted-1",
              agentName: "Revenue agent",
              status,
              display: { statusText: status },
              evidence: {
                warehouse: "123e4567-e89b-12d3-a456-426614174000",
              },
              ...detailOverrides,
            })
          : undefined,
      isLoading: false,
      refetch: mockRefetchWorkspaceRunDetail,
    }),
  );
  mockGetSharedWorkspaceSessions.mockResolvedValue({
    data: {
      items: [
        buildSharedSession("persisted-1", "Persisted shared session", {
          runId: "run-persisted-1",
          isLocalShell: false,
          agentName: "Revenue agent",
          status,
        }),
      ],
      nextCursor: null,
    },
  });

  render(<AgentWorkspacePage />);

  const persistedSession = await findSessionButton("Persisted shared session");
  fireEvent.click(persistedSession);
  await screen.findByTestId("workspace-run-detail");
  return persistedSession;
};

const getSelectedSessionStorageKey = (sourceFlowId = "flow-1") =>
  `agent-workspace:selected-session:${sourceFlowId}`;

const getSelectedRunStorageKey = (sourceFlowId = "flow-1") =>
  `agent-workspace:selected-run:${sourceFlowId}`;

const setupSharedRunSelectionSessions = () => {
  mockGetSharedWorkspaceSessions.mockResolvedValue(
    buildSharedSessionsResponse([
      buildSharedSession("persisted-a", "Persisted run A", {
        runId: "run-persisted-a",
        isDefault: false,
      }),
      buildSharedSession("persisted-b", "Persisted run B", {
        runId: "run-persisted-b",
        isDefault: false,
      }),
    ]),
  );
};

const expectLastSharedSessionQueryParams = (
  expectedParams: Record<string, unknown>,
) => {
  expect(mockUseGetSharedWorkspaceSessions).toHaveBeenLastCalledWith(
    expect.objectContaining({
      sourceFlowId: "flow-1",
      limit: 50,
      ...expectedParams,
    }),
    { enabled: false, retry: false },
  );
};

const isWorkspaceQueryEnabled = (
  params: { runId?: string },
  options?: { enabled?: boolean },
) => !!params.runId && (options?.enabled ?? true);

const buildPanelQueryResult = <T,>(
  params: { runId?: string; activeTab?: string },
  options: { enabled?: boolean } | undefined,
  data: T,
  refetch: jest.Mock,
) => ({
  data: isWorkspaceQueryEnabled(params, options) ? data : undefined,
  isLoading: false,
  error: null,
  refetch,
});

type WorkspaceQueryCall = [
  params: { runId?: string; activeTab?: string; limit?: number },
  options?: { enabled?: boolean },
];

const getWorkspaceQueryCalls = (
  hook: jest.Mock,
  expected: { runId?: string; activeTab?: string; enabled?: boolean },
) =>
  (hook.mock.calls as WorkspaceQueryCall[]).filter(([params, options]) => {
    const optionEnabled = options?.enabled ?? true;
    return (
      (expected.runId === undefined || params.runId === expected.runId) &&
      (expected.activeTab === undefined ||
        params.activeTab === expected.activeTab) &&
      (expected.enabled === undefined || optionEnabled === expected.enabled)
    );
  });

const expectWorkspaceQueryCall = (
  hook: jest.Mock,
  expected: { runId: string; activeTab?: string; enabled: boolean },
) => {
  expect(getWorkspaceQueryCalls(hook, expected).length).toBeGreaterThan(0);
};

const expectNoEnabledRunScopedInspectorTabQueries = () => {
  for (const hook of [
    mockUseGetWorkspaceRunGuardrails,
    mockUseGetWorkspaceRunEvidence,
    mockUseGetWorkspaceRunTraceSummary,
    mockUseGetWorkspaceRunTrace,
    mockUseGetWorkspaceRunMemory,
    mockUseGetWorkspaceRunOps,
  ]) {
    const enabledCalls = (hook.mock.calls as WorkspaceQueryCall[]).filter(
      ([, options]) => options?.enabled === true,
    );
    expect(enabledCalls).toHaveLength(0);
  }
};

const expectNoEnabledRunScopedWorkspaceQueries = () => {
  for (const hook of [
    mockUseGetWorkspaceRunDetail,
    mockUseGetWorkspaceRunTopBar,
    mockUseGetWorkspaceRunMessages,
    mockUseGetWorkspaceRunGuardrails,
    mockUseGetWorkspaceRunEvidence,
    mockUseGetWorkspaceRunEvents,
    mockUseGetWorkspaceRunTraceSummary,
    mockUseGetWorkspaceRunTrace,
    mockUseGetWorkspaceRunMemory,
    mockUseGetWorkspaceRunOps,
  ]) {
    expect(getWorkspaceQueryCalls(hook, { enabled: true })).toHaveLength(0);
  }
};

const getTraceConsoleBar = () => screen.getByTestId("trace-console-bar");

const getTraceConsoleHeightElement = () => {
  const heightElement = getTraceConsoleBar().parentElement;
  if (!heightElement) throw new Error("Trace console height element not found");
  return heightElement;
};

const openRawTraceConsoleTab = () => {
  const traceConsole = getTraceConsoleBar();
  fireEvent.click(
    within(traceConsole).getByRole("button", {
      name: "Open Raw events tab",
    }),
  );
  return traceConsole;
};

const resizeTraceConsoleTo = (height: number) => {
  const currentHeight = Number.parseFloat(
    getTraceConsoleHeightElement().style.height,
  );
  const startY = 300;
  const targetStartHeight = Number.isFinite(currentHeight)
    ? currentHeight
    : 260;
  const clientY = startY - (height - targetStartHeight);
  const resizeHandle = screen.getByRole("separator", {
    name: "Resize trace console",
  });

  fireEvent(
    resizeHandle,
    new MouseEvent("pointerdown", { bubbles: true, clientY: startY }),
  );
  fireEvent(
    document,
    new MouseEvent("pointermove", { bubbles: true, clientY }),
  );
  fireEvent(document, new MouseEvent("pointerup", { bubbles: true }));
};

const expectMainConversationPrimary = (mainPanel: HTMLElement) => {
  expect(
    within(mainPanel).getByTestId("conversation-centered-column"),
  ).toBeInTheDocument();
  for (const tabName of [
    "Overview",
    "Guardrails",
    "Evidence",
    "Trace",
    "Memory",
    "Ops",
  ]) {
    expect(
      within(mainPanel).queryByRole("tab", { name: tabName }),
    ).not.toBeInTheDocument();
  }
};

const getInspectorPanel = () => {
  const contentRow = screen.getByTestId("agent-workspace-content-row");
  const inspectorPanel = contentRow.querySelector("aside");
  if (!inspectorPanel) throw new Error("Inspector panel not found");
  return inspectorPanel as HTMLElement;
};

const resizeInspectorPanelTo = (width: number) => {
  const inspectorPanel = getInspectorPanel();
  const currentWidth = Number.parseFloat(inspectorPanel.style.width);
  const startX = 900;
  const targetStartWidth = Number.isFinite(currentWidth) ? currentWidth : 380;
  const clientX = startX - (width - targetStartWidth);
  const resizeHandle = screen.getByRole("separator", {
    name: "Resize inspector panel",
  });

  fireEvent(
    resizeHandle,
    new MouseEvent("pointerdown", { bubbles: true, clientX: startX }),
  );
  fireEvent(
    document,
    new MouseEvent("pointermove", { bubbles: true, clientX }),
  );
  fireEvent(document, new MouseEvent("pointerup", { bubbles: true }));
};

const expectRawTraceConsoleTabSelected = () => {
  const traceConsole = getTraceConsoleBar();

  expect(
    within(traceConsole).getByText("Trace API raw detail"),
  ).toBeInTheDocument();
  expect(
    within(traceConsole).queryByText("Trace API lane"),
  ).not.toBeInTheDocument();
};

const expectTraceConsoleExpandedAtHeight = (height: string) => {
  expect(
    within(getTraceConsoleBar()).queryByRole("button", {
      name: "Expand trace console",
    }),
  ).not.toBeInTheDocument();
  expect(getTraceConsoleHeightElement()).toHaveStyle({ height });
};

const getWorkspaceStreamRefetchMocks = () => [
  mockRefetchWorkspaceRunDetail,
  mockRefetchWorkspaceRunTopBar,
  mockRefetchWorkspaceRunMessages,
  mockRefetchWorkspaceRunGuardrails,
  mockRefetchWorkspaceRunTrace,
  mockRefetchWorkspaceRunTraceSummary,
  mockRefetchWorkspaceRunOps,
  mockRefetchWorkspaceRunMemory,
  mockRefetchWorkspaceRunEvents,
];

const clearWorkspaceStreamRefetchMocks = () => {
  mockQueryClient.invalidateQueries.mockClear();
  mockQueryClient.setQueriesData.mockClear();
  for (const refetchMock of getWorkspaceStreamRefetchMocks()) {
    refetchMock.mockClear();
  }
};

const selectInspectorTab = (tabName: string) => {
  const inspectorPanel = getInspectorPanel();
  const tab = within(inspectorPanel).getByRole("tab", { name: tabName });
  fireEvent.click(tab);
  expect(tab).toHaveAttribute("aria-selected", "true");
  return { inspectorPanel, tab };
};

const expectInspectorTabSelected = (
  inspectorPanel: HTMLElement,
  tabName: string,
) => {
  expect(
    within(inspectorPanel).getByRole("tab", { name: tabName }),
  ).toHaveAttribute("aria-selected", "true");
};

const expectWorkspaceStreamInvalidations = (
  queryKeyNames: string[],
  runId = "run-created-1",
) => {
  const matchingInvalidations =
    mockQueryClient.invalidateQueries.mock.calls.filter(([filters]) =>
      queryKeyNames.some(
        (queryKeyName) =>
          filters?.queryKey?.[0] === queryKeyName &&
          filters?.queryKey?.[1] === runId,
      ),
    );
  expect(matchingInvalidations).toHaveLength(queryKeyNames.length);
  for (const queryKeyName of queryKeyNames) {
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: [queryKeyName, runId],
    });
  }
};

const expectOnlyWorkspaceStreamRefetches = (refetchMocks: jest.Mock[]) => {
  for (const refetchMock of refetchMocks) {
    expect(refetchMock).toHaveBeenCalledTimes(1);
  }
  for (const refetchMock of getWorkspaceStreamRefetchMocks()) {
    if (!refetchMocks.includes(refetchMock)) {
      expect(refetchMock).not.toHaveBeenCalled();
    }
  }
};

const setupDefaultMocks = () => {
  mockStreamWorkspaceRunMessage.mockImplementation((payload) =>
    mockSendWorkspaceRunMessage(payload),
  );
  mockUsePostCreateOwnerPrivateWorkspaceRun.mockImplementation(() => ({
    mutateAsync: mockCreateOwnerPrivateWorkspaceRun,
  }));
  mockUsePostCreateSharedWorkspaceRun.mockImplementation(() => ({
    mutateAsync: mockCreateSharedWorkspaceRun,
    isPending: mockIsCreatingSharedWorkspaceRun,
  }));
  mockUseGetSharedWorkspaceSessions.mockImplementation(() => ({
    refetch: mockGetSharedWorkspaceSessions,
    isFetching: false,
    error: null,
    ...mockSharedWorkspaceSessionsQueryState,
  }));
  mockConversationMessages.length = 0;
  mockConversationMessagesError = null;
  mockConversationMessagesVersion = 0;
  mockConversationHookSelectedSessionIds.length = 0;
  mockConversationMessageListeners.clear();
  mockQueryClient.getQueryData.mockImplementation((queryKey) =>
    getMockConversationQueryData(queryKey),
  );
  mockQueryClient.setQueryData.mockImplementation(
    (queryKey, updater) =>
      applyMockConversationQueryUpdate({ queryKey }, updater).value,
  );
  mockQueryClient.setQueriesData.mockImplementation((filters, updater) => {
    const conversationUpdate = applyMockConversationQueryUpdate(
      filters,
      updater,
    );
    return conversationUpdate.handled ? conversationUpdate.value : undefined;
  });
  mockQueryClient.invalidateQueries.mockResolvedValue(undefined);
  mockQueryClient.refetchQueries.mockResolvedValue(undefined);
  mockSharedWorkspaceSessionsQueryState = {};
  mockIsCreatingSharedWorkspaceRun = false;
  mockIsSendingWorkspaceRunMessage = false;
  mockIsCancelingWorkspaceRun = false;
  mockIsUpdatingRun = false;
  mockDeselectSessionOnSidebarRender = false;
  mockRouteParams = { id: "flow-1" };
  capturedAnchorDownloads = [];
  mockGetCookie.mockReturnValue("existing-client-id");
  mockGetFlow.mockResolvedValue(publicFlow);
  mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
    data: { items: [] },
    isLoading: false,
  });
  mockUploadWorkspaceRunAttachment.mockImplementation((payload, options) => {
    options?.onSuccess?.({
      id: `uploaded-${payload.file.name}`,
      filename: payload.file.name,
      mimeType: payload.file.type,
      sizeBytes: payload.file.size,
      createdAt: "2026-01-03T12:00:00Z",
      uri: `flow/${payload.file.name}`,
      filePath: `flow/${payload.file.name}`,
    });
    options?.onSettled?.();
  });
  mockCreateOwnerPrivateWorkspaceRun.mockImplementation(() => {
    throw new Error(
      "AgentWorkspacePage must not use owner/private workspace run creation.",
    );
  });
  mockCreateSharedWorkspaceRun.mockResolvedValue({
    id: "run-created-1",
    sessionId: "default-session",
    status: "RUNNING",
    title: "Default Session",
  });
  mockCancelWorkspaceRun.mockResolvedValue({
    status: "FAILED",
    run: {
      id: "run-created-1",
      status: "FAILED",
      title: "Default Session",
    },
  });
  mockSendWorkspaceRunMessage.mockResolvedValue({
    id: "message-1",
    sessionId: "default-session",
    timestamp: "2026-01-03T12:03:00Z",
    actor: "user",
    sender: "User",
    senderName: "User",
    text: "Follow-up prompt",
    files: [],
    error: false,
    edit: false,
    category: "message",
    contentBlocks: [],
    executionMetadata: {
      runId: "run-created-1",
      runStatus: "RUNNING",
    },
  });
  mockRenameSharedWorkspaceSession.mockResolvedValue({});
  mockDeleteSharedWorkspaceSession.mockResolvedValue(undefined);
  mockBranchWorkspaceRun.mockResolvedValue(
    buildWorkspaceRunDetail({ id: "run-branched-1" }),
  );
  mockExportWorkspaceRun.mockResolvedValue({
    data: JSON.stringify({ id: "run-created-1" }),
    headers: {},
  });
  mockRollbackWorkspaceRunMemory.mockResolvedValue({
    id: "memory-row-api",
    rolledBack: true,
  });
  mockExportWorkspaceRunMemory.mockResolvedValue({
    data: new Blob([JSON.stringify({ items: [] })], {
      type: "application/json",
    }),
    headers: {},
  });
  mockPatchWorkspaceRun.mockResolvedValue(buildWorkspaceRunDetail());
  mockResolveWorkspaceApproval.mockResolvedValue({
    id: "approval-pending-1",
    runId: "run-persisted-1",
    title: "Approval resolved",
    status: "APPROVED",
    recommendedAction: "approve",
    createdAt: "2026-01-03T12:00:00Z",
    resolvedAt: "2026-01-03T12:05:00Z",
  });
  mockGetSharedWorkspaceSessions.mockResolvedValue({
    data: { items: [], nextCursor: null },
  });
  mockRefetchWorkspaceRunDetail.mockResolvedValue({ data: undefined });
  mockRefetchWorkspaceRunTopBar.mockResolvedValue({ data: undefined });
  mockRefetchWorkspaceRunMessages.mockResolvedValue({
    data: { items: [], nextCursor: null },
  });
  mockRefetchWorkspaceRunEvents.mockResolvedValue({
    data: { items: [], nextCursor: null },
  });
  const defaultRunDetailsById = new Map<
    string,
    ReturnType<typeof buildWorkspaceRunDetail>
  >();
  mockUseGetWorkspaceRunDetail.mockImplementation(
    (params: { runId?: string }, options?: { enabled?: boolean }) => {
      if (!params.runId || options?.enabled === false) {
        return {
          data: undefined,
          isLoading: false,
          refetch: mockRefetchWorkspaceRunDetail,
        };
      }

      if (!defaultRunDetailsById.has(params.runId)) {
        defaultRunDetailsById.set(
          params.runId,
          buildWorkspaceRunDetail({
            id: params.runId,
            ...getDefaultWorkspaceRunDetailOverrides(params.runId),
          }),
        );
      }

      return {
        data: defaultRunDetailsById.get(params.runId),
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      };
    },
  );
  mockUseGetWorkspaceRunTopBar.mockImplementation(
    (params: { runId?: string }, options?: { enabled?: boolean }) => ({
      data: undefined,
      isLoading: false,
      isFetching: false,
      refetch: mockRefetchWorkspaceRunTopBar,
    }),
  );
  mockUseGetWorkspaceRunMessages.mockImplementation(
    (params: { runId?: string }, options?: { enabled?: boolean }) => ({
      data:
        params.runId && options?.enabled !== false
          ? { items: [], nextCursor: null }
          : undefined,
      isLoading: false,
      error: null,
      refetch: mockRefetchWorkspaceRunMessages,
    }),
  );
  mockUseGetWorkspaceRunGuardrails.mockImplementation(
    (params: { runId?: string }, options?: { enabled?: boolean }) =>
      buildPanelQueryResult(
        params,
        options,
        {
          summary: { passed: 2, total: 2, status: "pass" },
          checks: [
            {
              id: "guardrails-check-api",
              name: "Guardrails API check",
              status: "pass",
              detail: "Guardrails API detail",
            },
          ],
          events: [
            {
              id: "guardrails-event-api",
              status: "pass",
              message: "Guardrails API event",
              createdAt: "12:04",
            },
          ],
        },
        mockRefetchWorkspaceRunGuardrails,
      ),
  );
  mockUseGetWorkspaceRunEvidence.mockImplementation(
    (
      params: { runId?: string; activeTab?: string },
      options?: { enabled?: boolean },
    ) =>
      buildPanelQueryResult(
        params,
        options,
        {
          summary: {
            warehouse: "api warehouse",
            source: "api source",
            freshness: "fresh",
            rowsScanned: "42",
            queryHash: "hash-api",
          },
          sources: [],
          evidenceSources: [
            {
              id: "evidence-source-api",
              name: "Evidence API source",
              nameRedacted: false,
              sourceType: "warehouse",
              confidence: 0.91,
              freshness: "4m",
              metadata: {},
              createdAt: "2026-01-03T12:04:00Z",
            },
          ],
          confidence: 0.91,
          freshness: "4m",
        },
        mockRefetchWorkspaceRunEvidence,
      ),
  );
  mockUseGetWorkspaceRunEvents.mockImplementation(
    (
      params: { runId?: string; limit?: number },
      options?: { enabled?: boolean },
    ) =>
      buildPanelQueryResult(
        params,
        options,
        { items: [], nextCursor: null },
        mockRefetchWorkspaceRunEvents,
      ),
  );
  mockUseGetWorkspaceRunTraceSummary.mockImplementation(
    (params: { runId?: string }, options?: { enabled?: boolean }) =>
      buildPanelQueryResult(
        params,
        options,
        {
          timeline: [
            {
              id: "trace-summary-api",
              time: "12:04",
              title: "Trace API summary",
              detail: "Trace API detail",
              tone: "green",
            },
          ],
        },
        mockRefetchWorkspaceRunTraceSummary,
      ),
  );
  mockUseGetWorkspaceRunTrace.mockImplementation(
    (params: { runId?: string }, options?: { enabled?: boolean }) =>
      buildPanelQueryResult(
        params,
        options,
        {
          lanes: [{ id: "trace-lane-api", label: "Trace API lane" }],
          segments: [
            {
              id: "trace-segment-api",
              left: 1,
              top: 1,
              width: 10,
              height: 8,
              tone: "blue",
            },
          ],
          rawEvents: [
            {
              id: "trace-raw-api",
              timestamp: "12:04",
              title: "Trace API raw event",
              message: "Trace API raw detail",
              level: "info",
            },
          ],
          retryGroups: [
            {
              id: "trace-retry-api",
              label: "Trace API retry group",
              reason: "Trace API retry reason",
              count: 2,
              events: [
                { id: "retry-event-api-1", message: "retry event 1" },
                { id: "retry-event-api-2", message: "retry event 2" },
              ],
            },
          ],
        },
        mockRefetchWorkspaceRunTrace,
      ),
  );
  mockUseGetWorkspaceRunMemory.mockImplementation(
    (
      params: { runId?: string; activeTab?: string },
      options?: { enabled?: boolean },
    ) =>
      buildPanelQueryResult(
        params,
        options,
        {
          items: [
            {
              id: "memory-row-api",
              scope: "session",
              operation: "set",
              key: "memory_api_key",
              value: "memory api value",
              redactedValue: null,
              reason: "memory api reason",
              expiry: "2026-02-01",
              rollbackAllowed: true,
              createdAt: "2026-01-03T12:04:00Z",
              traceEventId: null,
            },
          ],
        },
        mockRefetchWorkspaceRunMemory,
      ),
  );
  mockUseGetWorkspaceUserUsageWindow.mockImplementation(() => ({
    data: { activeRunCount: 0, maxConcurrentRuns: 5 },
    isLoading: false,
    isFetching: false,
    error: null,
    refetch: jest.fn(),
  }));
  mockUseGetWorkspaceRunOps.mockImplementation(
    (params: { runId?: string }, options?: { enabled?: boolean }) =>
      buildPanelQueryResult(
        params,
        options,
        {
          items: [
            {
              id: "ops-metric-api",
              name: "latency",
              value: 320,
              unit: "ms",
              status: "pass",
              recordedAt: "12:04",
            },
            {
              id: "ops-retry-count-api",
              name: "retry_count",
              value: 7,
              unit: null,
              status: "warning",
              recordedAt: "12:04",
            },
            {
              id: "ops-spike-count-api",
              name: "spikeCount",
              value: 5,
              unit: null,
              status: "warning",
              recordedAt: "12:04",
            },
            {
              id: "ops-event-count-api",
              name: "event_count",
              value: 42,
              unit: null,
              status: "pass",
              recordedAt: "12:04",
            },
            {
              id: "ops-budget-label-api",
              name: "budgetUsedLabel",
              value: "$0.700 / $1.000",
              unit: null,
              status: "warning",
              recordedAt: "12:04",
            },
          ],
          opsEvalMetrics: [
            {
              id: "ops-eval-api",
              name: "Ops API eval",
              score: 0.94,
              threshold: 0.9,
              status: "pass",
            },
          ],
          opsSignals: [
            {
              id: "ops-signal-api",
              label: "Ops API signal",
              value: "healthy",
            },
          ],
          latencySamples: [{ timestamp: "12:04", p50Ms: 180, p95Ms: 320 }],
          regressionWatch: {
            openCount: 0,
            label: "Ops API regression watch",
            trendPoints: [],
          },
          computedAt: "2026-01-03T12:04:00Z",
        },
        mockRefetchWorkspaceRunOps,
      ),
  );
  mockGetInputsAndOutputs.mockReturnValue({
    inputs: [{ id: "in-1" }],
    outputs: [{ id: "out-1" }],
  });
};

describe("AgentWorkspacePage", () => {
  beforeEach(() => {
    jest.resetAllMocks();
    window.localStorage.clear();
    window.sessionStorage.clear();
    document.title = originalDocumentTitle;
    installMockEventSource();
    setupDefaultMocks();
  });

  afterEach(() => {
    cleanup();
    mockConversationMessageListeners.clear();
    resetMockEventSource();
    window.localStorage.clear();
    window.sessionStorage.clear();
    document.title = originalDocumentTitle;
    jest.useRealTimers();
    jest.restoreAllMocks();
  });

  it("selecting a run writes the selected session and run to source-flow storage", async () => {
    setupSharedRunSelectionSessions();

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted run A");
    fireEvent.click(await findSessionButton("Persisted run B"));

    await waitFor(() => {
      expect(getSessionButton("Persisted run B")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    expect(window.localStorage.getItem(getSelectedSessionStorageKey())).toBe(
      "persisted-b",
    );
    expect(window.localStorage.getItem(getSelectedRunStorageKey())).toBe(
      "run-persisted-b",
    );
  });

  it("renders selected-session conversation history in Memory from the page-owned conversation result", async () => {
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "conversation-user-a",
        sessionId: "persisted-1",
        role: "user",
        senderName: "Pat",
        text: "Memory transcript user message",
      }),
      buildWorkspaceRunMessage({
        id: "conversation-tool-a",
        sessionId: "persisted-1",
        role: "tool",
        senderName: "tool",
        text: "TOOL_SECRET_SHOULD_NOT_RENDER",
      }),
      buildWorkspaceRunMessage({
        id: "conversation-assistant-a",
        sessionId: "persisted-1",
        role: "assistant",
        senderName: "Revenue agent",
        text: "Memory transcript assistant message",
      }),
    ]);

    await setupPersistedWorkspaceSession();
    const inspectorPanel = getInspectorPanel();

    fireEvent.click(
      within(inspectorPanel).getByRole("tab", { name: "Memory" }),
    );

    expect(
      await within(inspectorPanel).findByText("Memory transcript user message"),
    ).toBeVisible();
    expect(
      within(inspectorPanel).getByText("Memory transcript assistant message"),
    ).toBeVisible();
    expect(
      within(inspectorPanel).queryByText("TOOL_SECRET_SHOULD_NOT_RENDER"),
    ).not.toBeInTheDocument();
    expect(mockConversationHookSelectedSessionIds).toContain("persisted-1");
  });

  it("removes the previous Memory transcript synchronously when the selected session changes", async () => {
    setupSharedRunSelectionSessions();
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "conversation-user-a",
        sessionId: "persisted-a",
        role: "user",
        text: "Session A transcript secret",
      }),
      buildWorkspaceRunMessage({
        id: "conversation-user-b",
        sessionId: "persisted-b",
        role: "user",
        text: "Session B transcript text",
      }),
    ]);

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted run A");
    const inspectorPanel = getInspectorPanel();
    fireEvent.click(
      within(inspectorPanel).getByRole("tab", { name: "Memory" }),
    );
    expect(
      await within(inspectorPanel).findByText("Session A transcript secret"),
    ).toBeVisible();

    fireEvent.click(await findSessionButton("Persisted run B"));

    await waitFor(() => {
      expect(
        within(inspectorPanel).queryByText("Session A transcript secret"),
      ).not.toBeInTheDocument();
    });
    expect(
      await within(inspectorPanel).findByText("Session B transcript text"),
    ).toBeVisible();
  });

  it("applies session rename events for non-selected sidebar sessions", async () => {
    setupSharedRunSelectionSessions();

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted run A");
    fireEvent.click(await findSessionButton("Persisted run B"));

    await waitFor(() => {
      expect(getSessionButton("Persisted run B")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    const source = await getActiveMockEventSource();

    await emitWorkspaceStreamEvent(source, "session.renamed", {
      session: {
        id: "persisted-a",
        title: "Renamed run A",
        run_id: "run-persisted-a",
      },
    });

    expect(querySessionButton("Persisted run A")).toBeUndefined();
    expect(await findSessionButton("Renamed run A")).toBeInTheDocument();
    expect(getSessionButton("Persisted run B")).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("syncs session.renamed titles across sidebar, run header, overview, and query caches", async () => {
    setupSharedRunSelectionSessions();

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted run A");
    fireEvent.click(await findSessionButton("Persisted run B"));
    await screen.findByTestId("workspace-run-detail");
    await waitFor(() => {
      expect(getSessionButton("Persisted run B")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    expect(screen.getAllByText("Persisted run B").length).toBeGreaterThan(1);

    const source = await getActiveMockEventSource();
    mockQueryClient.invalidateQueries.mockClear();

    await emitWorkspaceStreamEvent(source, "session.renamed", {
      session: {
        id: "persisted-b",
        title: "Generated title",
        agentName: "Revenue agent",
        timeLabel: "now",
        runId: "run-persisted-b",
        status: "RUNNING",
      },
      source: "ai",
    });

    await waitFor(() => {
      expect(querySessionButton("Persisted run B")).toBeUndefined();
      expect(getSessionButton("Generated title")).toBeInTheDocument();
      expect(
        screen.getAllByText("Generated title").length,
      ).toBeGreaterThanOrEqual(3);
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetSharedWorkspaceSessions"],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-persisted-b"],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTopBar", "run-persisted-b"],
    });
  });

  it("reload restores the selected run and messages query uses the restored runId", async () => {
    setupSharedRunSelectionSessions();
    window.localStorage.setItem(getSelectedSessionStorageKey(), "persisted-b");
    window.localStorage.setItem(getSelectedRunStorageKey(), "run-persisted-b");

    const { unmount } = render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(getSessionButton("Persisted run B")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    await waitFor(() => {
      expect(mockUseGetWorkspaceRunMessages).toHaveBeenCalledWith(
        { runId: "run-persisted-b", limit: 50, order_by: "timestamp" },
        { enabled: true, retry: false },
      );
    });

    unmount();
    jest.clearAllMocks();
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-b", "Persisted run B", {
          runId: "run-persisted-b",
        }),
      ]),
    );

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(getSessionButton("Persisted run B")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    await waitFor(() => {
      expect(mockUseGetWorkspaceRunMessages).toHaveBeenCalledWith(
        { runId: "run-persisted-b", limit: 50, order_by: "timestamp" },
        { enabled: true, retry: false },
      );
    });
  });

  it("missing stored run falls back to Default Session and manual reselect still works", async () => {
    setupSharedRunSelectionSessions();
    window.localStorage.setItem(getSelectedSessionStorageKey(), "persisted-b");
    window.localStorage.setItem(getSelectedRunStorageKey(), "run-missing");

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(getSessionButton("Default Session")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    expect(window.localStorage.getItem(getSelectedSessionStorageKey())).toBe(
      "default-session",
    );
    expect(window.localStorage.getItem(getSelectedRunStorageKey())).toBeNull();

    fireEvent.click(await findSessionButton("Persisted run B"));

    await waitFor(() => {
      expect(getSessionButton("Persisted run B")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    expect(window.localStorage.getItem(getSelectedSessionStorageKey())).toBe(
      "persisted-b",
    );
    expect(window.localStorage.getItem(getSelectedRunStorageKey())).toBe(
      "run-persisted-b",
    );
  });

  it("unauthorized restored run clears stale storage, falls back to Default Session, and allows manual reselect", async () => {
    setupSharedRunSelectionSessions();
    window.localStorage.setItem(getSelectedSessionStorageKey(), "persisted-b");
    window.localStorage.setItem(getSelectedRunStorageKey(), "run-persisted-b");
    const blockedRunIds = new Set(["run-persisted-b"]);
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId &&
          !blockedRunIds.has(params.runId) &&
          options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: params.runId,
                ...getDefaultWorkspaceRunDetailOverrides(params.runId),
              })
            : undefined,
        isLoading: false,
        error:
          params.runId &&
          blockedRunIds.has(params.runId) &&
          options?.enabled !== false
            ? { response: { status: 403 } }
            : null,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(getSessionButton("Default Session")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    expect(window.localStorage.getItem(getSelectedSessionStorageKey())).toBe(
      "default-session",
    );
    expect(window.localStorage.getItem(getSelectedRunStorageKey())).toBeNull();

    blockedRunIds.clear();
    fireEvent.click(await findSessionButton("Persisted run B"));

    await waitFor(() => {
      expect(getSessionButton("Persisted run B")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    expect(window.localStorage.getItem(getSelectedSessionStorageKey())).toBe(
      "persisted-b",
    );
    expect(window.localStorage.getItem(getSelectedRunStorageKey())).toBe(
      "run-persisted-b",
    );
  });

  it("hides evidence scope controls while still loading scope defaults", async () => {
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          {
            id: "123e4567-e89b-42d3-a456-426614174000",
            scope: "finance_curated",
            label: "Finance curated",
            tenantId: null,
            runCount: 2,
            disabled: false,
          },
        ],
      },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });

    render(<AgentWorkspacePage />);
    await findSessionButton("Default Session");
    openWorkspaceComposerToolsMenu();

    expect(
      screen.getByTestId("workspace-composer-tools-menu"),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Select scope/i }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByTestId("workspace-evidence-scope-popover"),
    ).not.toBeInTheDocument();
  });

  it("does not expose unavailable evidence scope state in the hidden composer UI", async () => {
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: { items: [] },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });

    render(<AgentWorkspacePage />);
    await findSessionButton("Default Session");
    openWorkspaceComposerToolsMenu();

    expect(
      screen.queryByText(/No selectable evidence scopes available/i),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("option", { name: /Finance curated/i }),
    ).not.toBeInTheDocument();
  });

  it("expands the composer slot when attachments are present so the textarea remains visible", async () => {
    render(<AgentWorkspacePage />);
    await findSessionButton("Default Session");

    const composerSlot = screen.getByTestId("workspace-composer-slot");
    expect(composerSlot).toHaveClass("h-[144px]", "sm:h-[128px]");

    await uploadComposerFile("tools-menu-evidence.csv");

    const textarea = screen.getByTestId("workspace-prompt-input");
    const tray = screen.getByTestId("workspace-attachment-tray");
    const footer = screen.getByTestId("workspace-composer-footer");

    expect(composerSlot).toHaveClass("h-[248px]", "sm:h-[232px]");
    expect(textarea).toBeVisible();
    expect(textarea).toHaveClass("min-h-[52px]");
    expect(tray).toBeInTheDocument();
    expect(tray).toHaveTextContent("tools-menu-evidence.csv");
    expect(
      within(tray).getByTestId("workspace-attachment-chip"),
    ).toHaveTextContent("tools-menu-evidence.csv");
    expect(
      within(footer).queryByTestId("workspace-attachment-chip"),
    ).not.toBeInTheDocument();
    expect(footer).not.toHaveTextContent("tools-menu-evidence.csv");
    expect(footer).toContainElement(
      screen.getByTestId("workspace-composer-tools-button"),
    );
    expect(screen.getByTestId("workspace-prompt-send")).toBeVisible();
  });

  it("does not render Snowflake or demo tool cards when persisted run detail has no tool data", async () => {
    await setupPersistedWorkspaceSession("RUNNING", {
      plan: [],
      stages: [
        { id: "stage-snowflake-label", label: "Snowflake", status: "DONE" },
      ],
      toolChoices: [],
      metadataJson: {
        toolChoices: [
          {
            id: "metadata-snowflake",
            name: "snowflake.run_sql",
            reason: "metadata must not drive overview tool cards",
            score: 1,
            selected: true,
          },
        ],
      },
    });

    const inspectorPanel = getInspectorPanel();

    expect(
      within(inspectorPanel).getByTestId("tool-choice-empty-state"),
    ).toHaveTextContent(
      "No API-backed tool candidates available for this run.",
    );
    expect(
      within(inspectorPanel).queryByText(/snowflake\.run_sql/i),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByText(/Authoritative \+ fresh financial source/i),
    ).not.toBeInTheDocument();
  });

  it("renders Snowflake in overview only when the run detail API returns it as a tool choice", async () => {
    await setupPersistedWorkspaceSession("RUNNING", {
      plan: [],
      toolChoices: [TEST_SNOWFLAKE_TOOL_CARD],
      metadataJson: {},
    });

    const inspectorPanel = getInspectorPanel();

    expect(
      within(inspectorPanel).getByText("snowflake.run_sql"),
    ).toBeInTheDocument();
    expect(
      within(inspectorPanel).getByText("Returned by persisted run detail API"),
    ).toBeInTheDocument();
  });

  it("rolls back a persisted run scope lock toggle after a forbidden PATCH", async () => {
    const patchDeferred =
      createDeferred<ReturnType<typeof buildWorkspaceRunDetail>>();
    const consoleErrorSpy = jest
      .spyOn(console, "error")
      .mockImplementation(() => undefined);
    mockPatchWorkspaceRun.mockReturnValueOnce(patchDeferred.promise);

    try {
      setMockConversationMessages([
        buildWorkspaceRunMessage({
          id: "message-persisted-conversation",
          sessionId: "persisted-1",
          text: "Persisted conversation content",
        }) as ConversationMessage,
      ]);

      await setupPersistedWorkspaceSession();

      fireEvent.click(
        screen.getByRole("button", { name: "Toggle scope lock" }),
      );

      expect(mockPatchWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-persisted-1",
          scopeLocked: true,
        }),
      );

      fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
      expect(
        screen.getByRole("button", { name: "Unlock scope" }),
      ).toBeInTheDocument();

      await act(async () => {
        patchDeferred.reject(
          Object.assign(new Error("Forbidden"), {
            response: { status: 403 },
          }),
        );
        await patchDeferred.promise.catch(() => undefined);
      });

      expect(
        await screen.findByText("Scope lock update failed"),
      ).toBeInTheDocument();
      expect(screen.getByText("Forbidden")).toBeInTheDocument();
      await waitFor(() => {
        expect(
          screen.getByRole("button", { name: "Lock scope" }),
        ).toBeInTheDocument();
      });
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Scope lock update failed",
        list: ["Forbidden"],
      });
      expect(consoleErrorSpy).not.toHaveBeenCalled();
    } finally {
      consoleErrorSpy.mockRestore();
    }
  });

  describe("RunInspectorPanel states", () => {
    it("renders the no-session inspector copy and keeps run-scoped inspector tab queries disabled", async () => {
      mockGetSharedWorkspaceSessions.mockResolvedValue(
        buildSharedSessionsResponse([
          buildSharedSession("backend-default", "Backend default session", {
            isDefault: true,
            runId: undefined,
          }),
        ]),
      );
      mockDeselectSessionOnSidebarRender = true;

      render(<AgentWorkspacePage />);

      await screen.findAllByText("Backend default session");

      const inspectorPanel = getInspectorPanel();
      await waitFor(() => {
        expect(
          within(inspectorPanel).getByText("No session selected"),
        ).toBeInTheDocument();
      });
      expect(
        within(inspectorPanel).getByText(
          "Select a run or create a local workspace shell to inspect run details.",
        ),
      ).toBeInTheDocument();
      expectNoEnabledRunScopedInspectorTabQueries();
    });

    it("shows the Inspector Overview skeleton while persisted run detail loads without center diagnostic tabs", async () => {
      mockGetSharedWorkspaceSessions.mockResolvedValue(
        buildSharedSessionsResponse([
          buildSharedSession("persisted-loading", "Persisted loading session", {
            runId: "run-loading-1",
            isLocalShell: false,
          }),
        ]),
      );
      mockUseGetWorkspaceRunDetail.mockImplementation(
        (params: { runId?: string }, options?: { enabled?: boolean }) => ({
          data: undefined,
          isLoading:
            params.runId === "run-loading-1" && options?.enabled !== false,
          refetch: mockRefetchWorkspaceRunDetail,
        }),
      );

      render(<AgentWorkspacePage />);

      const persistedSession = await findSessionButton(
        "Persisted loading session",
      );
      fireEvent.click(persistedSession);

      const inspectorPanel = getInspectorPanel();
      await waitFor(() => {
        const loadingSection = within(inspectorPanel).getByTestId(
          "inspector-section-loading",
        );
        expect(
          within(loadingSection).getByText("Overview"),
        ).toBeInTheDocument();
      });

      const mainPanel = screen.getByTestId("workspace-run-loading");
      expect(mainPanel).toHaveTextContent("Loading run...");
      for (const tabName of [
        "Overview",
        "Guardrails",
        "Evidence",
        "Trace",
        "Memory",
        "Ops",
      ]) {
        expect(
          within(mainPanel).queryByRole("tab", { name: tabName }),
        ).not.toBeInTheDocument();
      }
    });
  });

  it("renders the workspace for a PUBLIC shared flow with IO", async () => {
    render(<AgentWorkspacePage />);

    expect(screen.getByText("Loading workspace...")).toBeInTheDocument();

    await waitFor(() => {
      expect(mockGetFlow).toHaveBeenCalledWith({ id: "flow-1", public: true });
      expect(mockSetCurrentFlow).toHaveBeenCalledWith(publicFlow);
    });

    expect(mockNavigate).not.toHaveBeenCalled();
    expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
      {
        sourceFlowId: "flow-1",
        q: undefined,
        status: undefined,
        limit: 50,
      },
      { enabled: false, retry: false },
    );
    expect(mockUsePostCreateSharedWorkspaceRun).toHaveBeenCalled();
    expect(mockUsePostCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
    await waitFor(() => {
      expect(
        screen.queryByText("Loading workspace..."),
      ).not.toBeInTheDocument();
    });

    expect(await screen.findByText("Alerts")).toBeInTheDocument();
    expect(document.title).toBe("Public Flow · Agent Workspace");

    const layoutRow = screen.getByTestId("agent-workspace-layout-row");
    const sidebarWrapper = layoutRow.firstElementChild as HTMLElement;
    const sidebar = sidebarWrapper.querySelector("aside");
    const rightColumn = screen.getByTestId("agent-workspace-right-column");
    const topBar = rightColumn.querySelector("header");

    expect(sidebar).toBeInTheDocument();
    expect(layoutRow).toHaveClass("min-h-0", "min-w-0");
    expect(sidebarWrapper).toHaveClass(
      "agent-workspace-sidebar-desktop",
      "min-h-0",
    );
    expect(rightColumn.parentElement).toBe(layoutRow);
    expect(sidebarWrapper.parentElement).toBe(layoutRow);
    expect(topBar).toBeInTheDocument();
    expect(topBar?.parentElement).toBe(rightColumn);

    expect(
      within(topBar as HTMLElement).getByRole("button", { name: "Run prompt" }),
    ).toBeInTheDocument();
    expect(
      within(topBar as HTMLElement).getByRole("button", { name: "Stop run" }),
    ).toBeInTheDocument();
  });

  it("keeps responsive shell classes and narrow-layout drawer entry points available", async () => {
    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(
        screen.queryByText("Loading workspace..."),
      ).not.toBeInTheDocument();
    });

    const layoutRow = screen.getByTestId("agent-workspace-layout-row");
    const rightColumn = screen.getByTestId("agent-workspace-right-column");
    const contentRow = screen.getByTestId("agent-workspace-content-row");
    const responsiveAccessRow = screen.getByTestId(
      "workspace-responsive-access-row",
    );

    expect(layoutRow.parentElement).toHaveClass(
      "h-screen",
      "w-screen",
      "min-h-0",
      "min-w-0",
      "overflow-hidden",
    );
    expect(layoutRow).toHaveClass("min-h-0", "min-w-0");
    expect(rightColumn).toHaveClass("min-h-0", "min-w-0");
    expect(contentRow).toHaveClass("min-h-0", "min-w-0");
    expect(screen.getByTestId("empty-workspace-session")).toHaveClass(
      "min-h-0",
      "min-w-0",
    );
    expect(responsiveAccessRow).toHaveClass(
      "overflow-x-auto",
      "lg:flex",
      "xl:hidden",
    );

    fireEvent.click(screen.getByTestId("workspace-sidebar-toggle"));
    expect(screen.getByTestId("workspace-sidebar-drawer")).toHaveClass(
      "min-h-0",
      "min-w-0",
      "lg:hidden",
    );

    fireEvent.click(screen.getByTestId("workspace-inspector-toggle"));
    expect(screen.getByTestId("workspace-inspector-drawer")).toHaveClass(
      "min-h-0",
      "min-w-0",
      "xl:hidden",
    );
  });

  it("opens exactly one EventSource stream for the selected run", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-a", "Persisted run A", {
          runId: "run-persisted-a",
          isDefault: true,
        }),
      ]),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted run A");
    await waitFor(() => expect(MockEventSource.instances).toHaveLength(1));

    expect(MockEventSource.constructedUrls).toHaveLength(1);
    expect(MockEventSource.constructedUrls[0]).toContain(
      "/runs/run-persisted-a/events/stream",
    );
  });

  it("closes the previous EventSource before opening a stream for a newly selected run", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-a", "Persisted run A", {
          runId: "run-persisted-a",
          isDefault: true,
        }),
        buildSharedSession("persisted-b", "Persisted run B", {
          runId: "run-persisted-b",
          isDefault: false,
        }),
      ]),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted run A");
    const firstSource = await getActiveMockEventSource();

    fireEvent.click(getSessionButton("Persisted run B"));

    await waitFor(() => expect(MockEventSource.instances).toHaveLength(2));
    expect(firstSource.closeCalls).toBe(1);
    expect(MockEventSource.constructedUrls).toEqual([
      expect.stringContaining("/runs/run-persisted-a/events/stream"),
      expect.stringContaining("/runs/run-persisted-b/events/stream"),
    ]);
  });

  it("ignores stale TopBar summaries that arrive after another run is selected", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-a", "Persisted run A", {
          runId: "run-persisted-a",
          isDefault: true,
        }),
        buildSharedSession("persisted-b", "Persisted run B", {
          runId: "run-persisted-b",
          isDefault: false,
        }),
      ]),
    );
    mockUseGetWorkspaceRunTopBar.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-persisted-b" && options?.enabled !== false
            ? {
                id: "run-persisted-a",
                title: "Late stale TopBar title",
                status: "FAILED",
                environment: "STALE",
                scope: "stale_scope",
                tenant: "tenant: stale",
                display: {
                  topBarTitle: "Late stale TopBar title",
                  statusText: "FAILED",
                },
                stages: [
                  {
                    id: "stale-stage",
                    label: "Plan",
                    status: "BLOCKED",
                    position: 1,
                  },
                ],
                metricsText: {
                  step: "step 9/9",
                  elapsed: "00:09:09",
                  events: "∞ 999",
                  p95: "p95 999ms",
                  tokens: "token 999",
                  cost: "$ 9.99",
                },
                approvalSummary: { pendingCount: 9 },
                notificationSummary: {
                  warningCount: 9,
                  errorCount: 9,
                  attentionCount: 9,
                },
              }
            : undefined,
        isLoading: false,
        isFetching: false,
        refetch: mockRefetchWorkspaceRunTopBar,
      }),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted run A");
    fireEvent.click(await findSessionButton("Persisted run B"));

    expect(
      (await screen.findAllByText("Persisted run B")).length,
    ).toBeGreaterThan(0);
    expect(
      screen.queryByText("Late stale TopBar title"),
    ).not.toBeInTheDocument();
    expect(getSessionButton("Persisted run B")).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("closes the active EventSource when AgentWorkspacePage unmounts", async () => {
    const view = render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();

    view.unmount();

    expect(source.closeCalls).toBe(1);
  });

  it.each([
    ["run.status.updated", "COMPLETED"],
    ["run.completed", "COMPLETED"],
    ["run.failed", "FAILED"],
  ])(
    "updates displayed run and session status and refetches detail for %s",
    async (eventType, status) => {
      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();
      mockQueryClient.invalidateQueries.mockClear();
      mockRefetchWorkspaceRunDetail.mockClear();

      await emitWorkspaceStreamEvent(source, eventType, {
        runId: "run-created-1",
        status,
      });

      expect(screen.getAllByText(status).length).toBeGreaterThan(0);
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunDetail", "run-created-1"],
      });
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunTopBar", "run-created-1"],
      });
      expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();
    },
  );

  it.each(["run.branched", "run.branch.created"])(
    "handles %s by refetching run detail and shared sessions",
    async (eventType) => {
      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();
      mockQueryClient.invalidateQueries.mockClear();
      mockRefetchWorkspaceRunDetail.mockClear();
      mockGetSharedWorkspaceSessions.mockClear();

      await emitWorkspaceStreamEvent(source, eventType, {
        runId: "run-created-1",
      });

      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunDetail", "run-created-1"],
      });
      expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
      await waitFor(() => {
        expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
      });
    },
  );

  it("handles canonical envelopes delivered through the default SSE message event", async () => {
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "cached-message-after-cancel",
        sessionId: "default-session",
        text: "Cached message survives cancellation",
      }) as ConversationMessage,
    ]);

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();
    mockQueryClient.invalidateQueries.mockClear();
    mockRefetchWorkspaceRunDetail.mockClear();
    mockRefetchWorkspaceRunTopBar.mockClear();

    await act(async () => {
      source.emitMessage({
        type: "run.status.updated",
        runId: "run-created-1",
        payload: { status: "COMPLETED" },
      });
    });

    expect(screen.getAllByText("COMPLETED").length).toBeGreaterThan(0);
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-created-1"],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTopBar", "run-created-1"],
    });
    expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();
  });

  it("invalidates and refetches messages and appends complete message.created payloads through query cache", async () => {
    let messageQueryData = {
      items: [] as WorkspaceRunMessageRead[],
      nextCursor: null,
    };
    mockUseGetWorkspaceRunTopBar.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data: undefined,
        isLoading: false,
        isFetching: false,
        refetch: mockRefetchWorkspaceRunTopBar,
      }),
    );
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId && options?.enabled !== false
            ? messageQueryData
            : undefined,
        isLoading: false,
        error: null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );
    mockQueryClient.setQueriesData.mockImplementation((filters, updater) => {
      const conversationUpdate = applyMockConversationQueryUpdate(
        filters,
        updater,
      );
      if (conversationUpdate.handled) return conversationUpdate.value;
      messageQueryData = updater(messageQueryData) ?? messageQueryData;
      return messageQueryData;
    });
    const streamedMessage = buildWorkspaceRunMessage({
      id: "message-streamed-1",
      text: "Streamed assistant answer",
      sender: "assistant",
      senderName: "api_detail_agent",
      actor: "assistant",
    });
    const view = render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();
    const { inspectorPanel } = selectInspectorTab("Trace");
    expectMainConversationPrimary(mainPanel);
    clearWorkspaceStreamRefetchMocks();

    await emitWorkspaceStreamEvent(source, "message.created", {
      runId: "run-created-1",
      message: streamedMessage,
    });
    view.rerender(<AgentWorkspacePage />);

    expect(mockQueryClient.setQueriesData).toHaveBeenCalledWith(
      { queryKey: ["useGetWorkspaceRunMessages", "run-created-1"] },
      expect.any(Function),
    );
    expectWorkspaceStreamInvalidations(["useGetWorkspaceRunMessages"]);
    expectOnlyWorkspaceStreamRefetches([mockRefetchWorkspaceRunMessages]);
    expectMainConversationPrimary(mainPanel);
    expectInspectorTabSelected(inspectorPanel, "Trace");
    expect(
      await screen.findByText("Streamed assistant answer"),
    ).toBeInTheDocument();
  });

  it("streams persisted-run submits through the streaming endpoint and completes without duplicate user messages", async () => {
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: { items: [] },
      isLoading: false,
    });
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-persisted-1" && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: "run-persisted-1",
                agentName: "Revenue agent",
                status: "RUNNING",
                display: { statusText: "RUNNING" },
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          buildSharedSession("persisted-1", "Persisted shared session", {
            runId: "run-persisted-1",
            isLocalShell: false,
            agentName: "Revenue agent",
            status: "RUNNING",
          }),
        ],
        nextCursor: null,
      },
    });
    let messageQueryData = {
      items: [] as WorkspaceRunMessageRead[],
      nextCursor: null,
    };
    const finishStream = createDeferred<void>();

    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-persisted-1" && options?.enabled !== false
            ? messageQueryData
            : undefined,
        isLoading: false,
        error: null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );
    mockQueryClient.setQueriesData.mockImplementation((filters, updater) => {
      const conversationUpdate = applyMockConversationQueryUpdate(
        filters,
        updater,
      );
      if (conversationUpdate.handled) return conversationUpdate.value;
      messageQueryData = updater(messageQueryData) ?? messageQueryData;
      return messageQueryData;
    });
    mockSendWorkspaceRunMessage.mockImplementationOnce(async (payload) => {
      payload.onEvent?.({
        type: "message.created",
        data: JSON.stringify({
          type: "message.created",
          runId: "run-persisted-1",
          payload: {
            message: buildWorkspaceRunMessage({
              id: "persisted-user-message-1",
              sessionId: "persisted-1",
              text: "Stream persisted prompt",
              actor: "user",
              sender: "User",
              senderName: "User",
            }),
          },
        }),
      });
      payload.onEvent?.({
        type: "message.created",
        data: JSON.stringify({
          type: "message.created",
          runId: "run-persisted-1",
          payload: {
            message: buildWorkspaceRunMessage({
              id: "persisted-user-message-1",
              sessionId: "persisted-1",
              text: "Stream persisted prompt",
              actor: "user",
              sender: "User",
              senderName: "User",
            }),
          },
        }),
      });
      payload.onEvent?.({
        type: "message.delta",
        data: JSON.stringify({
          type: "message.delta",
          runId: "run-persisted-1",
          payload: {
            messageId: "persisted-assistant-message-1",
            sessionId: "persisted-1",
            delta: "First",
          },
        }),
      });
      await finishStream.promise;
      payload.onEvent?.({
        type: "message.delta",
        data: JSON.stringify({
          type: "message.delta",
          runId: "run-persisted-1",
          payload: {
            messageId: "persisted-assistant-message-1",
            sessionId: "persisted-1",
            delta: " second",
          },
        }),
      });
      payload.onEvent?.({
        type: "message.completed",
        data: JSON.stringify({
          type: "message.completed",
          runId: "run-persisted-1",
          payload: {
            message: buildWorkspaceRunMessage({
              id: "persisted-assistant-message-1",
              sessionId: "persisted-1",
              text: "Completed assistant response",
              actor: "assistant",
              sender: "assistant",
              senderName: "api_detail_agent",
            }),
          },
        }),
      });
      return { runId: payload.runId };
    });
    mockStreamWorkspaceRunMessage.mockImplementationOnce(async (payload) => {
      const response = await mockSendWorkspaceRunMessage(payload);
      mockQueryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunMessages", payload.runId],
      });
      mockQueryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunDetail", payload.runId],
      });
      mockQueryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunTopBar", payload.runId],
      });
      mockQueryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunEvents", payload.runId],
      });
      await mockRefetchWorkspaceRunMessages();
      await mockRefetchWorkspaceRunDetail();
      await mockRefetchWorkspaceRunTopBar();
      await mockRefetchWorkspaceRunEvents();
      return response;
    });

    const view = render(<AgentWorkspacePage />);
    fireEvent.click(await findSessionButton("Persisted shared session"));
    await screen.findByTestId("workspace-run-detail");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    });
    fireEvent.change(textarea, {
      target: { value: "Stream persisted prompt" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockStreamWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-persisted-1",
          text: "Stream persisted prompt",
          onEvent: expect.any(Function),
          signal: expect.any(AbortSignal),
        }),
      );
    });
    view.rerender(<AgentWorkspacePage />);

    expect(
      screen.getAllByText("Stream persisted prompt").length,
    ).toBeGreaterThan(0);
    expect(await screen.findByText("First")).toBeInTheDocument();
    expect(
      messageQueryData.items.filter(
        (message) => message.id === "persisted-user-message-1",
      ),
    ).toHaveLength(1);

    await act(async () => {
      finishStream.resolve();
    });
    await waitFor(() => {
      expect(mockRefetchWorkspaceRunMessages).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunEvents).toHaveBeenCalled();
    });
    view.rerender(<AgentWorkspacePage />);

    expect(
      await screen.findByText("Completed assistant response"),
    ).toBeInTheDocument();
    expect(screen.queryByText("First second")).not.toBeInTheDocument();
    expect(
      messageQueryData.items.filter((message) => message.actor === "user"),
    ).toHaveLength(1);
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunMessages", "run-persisted-1"],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-persisted-1"],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTopBar", "run-persisted-1"],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunEvents", "run-persisted-1"],
    });
  });

  it("keeps cached conversation messages visible when the messages request is canceled", async () => {
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-created-1" && options?.enabled !== false
            ? {
                items: [
                  buildWorkspaceRunMessage({
                    id: "cached-message-after-cancel",
                    text: "Cached message survives cancellation",
                  }),
                ],
                nextCursor: null,
              }
            : undefined,
        isLoading: false,
        error:
          params.runId === "run-created-1" && options?.enabled !== false
            ? {
                name: "CanceledError",
                code: "ERR_CANCELED",
                message: "canceled",
              }
            : null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "cached-message-after-cancel",
        sessionId: "default-session",
        text: "Cached message survives cancellation",
      }) as ConversationMessage,
    ]);

    expect(
      screen.getByText("Cached message survives cancellation"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Could not load conversation messages."),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("canceled")).not.toBeInTheDocument();
  });

  it("renders the conversation messages error card for non-cancellation errors", async () => {
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-created-1" && options?.enabled !== false
            ? { items: [], nextCursor: null }
            : undefined,
        isLoading: false,
        error:
          params.runId === "run-created-1" && options?.enabled !== false
            ? new Error("Network unavailable")
            : null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );

    mockConversationMessagesError = new Error("Network unavailable");

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();

    expect(screen.getByTestId("workspace-messages-error")).toBeInTheDocument();
    expect(
      screen.getByText("Could not load conversation messages."),
    ).toBeInTheDocument();
    expect(screen.getByText("Network unavailable")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it.each([
    [
      "trace.event.created",
      [
        "useGetWorkspaceRunTrace",
        "useGetWorkspaceRunTraceSummary",
        "useGetWorkspaceRunTopBar",
      ],
      [
        mockRefetchWorkspaceRunTrace,
        mockRefetchWorkspaceRunTraceSummary,
        mockRefetchWorkspaceRunTopBar,
      ],
    ],
    [
      "guardrail.check.updated",
      [
        "useGetWorkspaceRunGuardrails",
        "useGetWorkspaceRunDetail",
        "useGetWorkspaceRunTopBar",
      ],
      [
        mockRefetchWorkspaceRunGuardrails,
        mockRefetchWorkspaceRunDetail,
        mockRefetchWorkspaceRunTopBar,
      ],
    ],
    [
      "approval.created",
      [
        "useGetWorkspaceRunDetail",
        "useGetWorkspaceRunTopBar",
        "useGetWorkspaceRunEvents",
      ],
      [
        mockRefetchWorkspaceRunDetail,
        mockRefetchWorkspaceRunTopBar,
        mockRefetchWorkspaceRunEvents,
      ],
    ],
    [
      "approval.resolved",
      [
        "useGetWorkspaceRunDetail",
        "useGetWorkspaceRunTopBar",
        "useGetWorkspaceRunEvents",
      ],
      [
        mockRefetchWorkspaceRunDetail,
        mockRefetchWorkspaceRunTopBar,
        mockRefetchWorkspaceRunEvents,
      ],
    ],
    [
      "evidence.source.created",
      ["useGetWorkspaceRunEvidence", "useGetWorkspaceRunDetail"],
      [mockRefetchWorkspaceRunEvidence, mockRefetchWorkspaceRunDetail],
    ],
    [
      "memory.entry.created",
      [
        "useGetWorkspaceRunMemory",
        "useGetWorkspaceRunDetail",
        "useGetWorkspaceRunEvents",
      ],
      [
        mockRefetchWorkspaceRunMemory,
        mockRefetchWorkspaceRunDetail,
        mockRefetchWorkspaceRunEvents,
      ],
    ],
    [
      "ops.metric.updated",
      ["useGetWorkspaceRunOps", "useGetWorkspaceRunTopBar"],
      [mockRefetchWorkspaceRunOps, mockRefetchWorkspaceRunTopBar],
    ],
  ])(
    "handles %s with the expected invalidations and refetches",
    async (eventType, queryKeyNames, refetchMocks) => {
      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();
      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, eventType, {
        runId: "run-created-1",
        traceEvent: {
          id: `trace-${eventType}`,
          timestamp: "2026-01-03T12:04:00Z",
          laneId: "trace",
          level: "info",
          message: `Streamed ${eventType}`,
        },
      });

      expectWorkspaceStreamInvalidations(queryKeyNames);
      expectOnlyWorkspaceStreamRefetches(refetchMocks);
      expect(mockQueryClient.setQueriesData).toHaveBeenCalledWith(
        { queryKey: ["useGetWorkspaceRunMessages", expect.any(String)] },
        expect.any(Function),
      );
    },
  );

  it.each([
    [
      "guardrail.check.updated",
      "Guardrail diagnostic text must stay out of conversation",
      [
        "useGetWorkspaceRunGuardrails",
        "useGetWorkspaceRunDetail",
        "useGetWorkspaceRunTopBar",
      ],
    ],
    [
      "evidence.source.created",
      "Evidence diagnostic text must stay out of conversation",
      ["useGetWorkspaceRunEvidence", "useGetWorkspaceRunDetail"],
    ],
    [
      "memory.entry.created",
      "Memory diagnostic text must stay out of conversation",
      [
        "useGetWorkspaceRunMemory",
        "useGetWorkspaceRunDetail",
        "useGetWorkspaceRunEvents",
      ],
    ],
  ])(
    "keeps %s secondary by invalidating inspector data without appending assistant messages",
    async (eventType, diagnosticText, queryKeyNames) => {
      let messageQueryData = {
        items: [
          buildWorkspaceRunMessage({
            id: "persisted-visible-assistant-message",
            text: "Persisted assistant text stays visible",
            sender: "assistant",
            senderName: "api_detail_agent",
            actor: "assistant",
          }),
        ] as WorkspaceRunMessageRead[],
        nextCursor: null,
      };
      mockUseGetWorkspaceRunMessages.mockImplementation(
        (params: { runId?: string }, options?: { enabled?: boolean }) => ({
          data:
            params.runId === "run-created-1" && options?.enabled !== false
              ? messageQueryData
              : undefined,
          isLoading: false,
          error: null,
          refetch: mockRefetchWorkspaceRunMessages,
        }),
      );
      mockQueryClient.setQueriesData.mockImplementation((filters, updater) => {
        const conversationUpdate = applyMockConversationQueryUpdate(
          filters,
          updater,
        );
        if (conversationUpdate.handled) return conversationUpdate.value;
        messageQueryData = updater(messageQueryData) ?? messageQueryData;
        return messageQueryData;
      });

      setMockConversationMessages([
        buildWorkspaceRunMessage({
          id: "persisted-visible-assistant-message",
          sessionId: "default-session",
          text: "Persisted assistant text stays visible",
          sender: "assistant",
          senderName: "api_detail_agent",
          actor: "assistant",
        }) as ConversationMessage,
      ]);

      const view = render(<AgentWorkspacePage />);

      const mainPanel = await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();
      expectMainConversationPrimary(mainPanel);
      expect(
        await screen.findByText("Persisted assistant text stays visible"),
      ).toBeInTheDocument();

      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, eventType, {
        runId: "run-created-1",
        payload: {
          message: diagnosticText,
          text: diagnosticText,
          actor: "assistant",
          sender: "assistant",
        },
        traceEvent: {
          id: `trace-${eventType}`,
          level: "info",
          message: diagnosticText,
        },
        guardrailCheck: {
          id: "guardrail-secondary-check",
          name: diagnosticText,
          status: "pass",
        },
        evidenceSource: {
          id: "evidence-secondary-source",
          name: diagnosticText,
          sourceType: "table",
        },
        memoryEntry: {
          id: "memory-secondary-entry",
          scope: "run",
          operation: "store",
          key: "secondary_memory",
          value: diagnosticText,
        },
      });
      view.rerender(<AgentWorkspacePage />);

      expectWorkspaceStreamInvalidations(queryKeyNames);
      expect(mockRefetchWorkspaceRunMessages).not.toHaveBeenCalled();
      expectMainConversationPrimary(mainPanel);
      expect(
        screen.getByText("Persisted assistant text stays visible"),
      ).toBeInTheDocument();
      expect(screen.queryByText(diagnosticText)).not.toBeInTheDocument();
      expect(messageQueryData.items.map((message) => message.text)).toEqual([
        "Persisted assistant text stays visible",
      ]);
    },
  );

  describe("Inspector stream invalidation", () => {
    it("refetches memory and events for memory stream events without resetting inspector or conversation state", async () => {
      render(<AgentWorkspacePage />);

      const mainPanel = await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();
      const { inspectorPanel } = selectInspectorTab("Memory");

      expectMainConversationPrimary(mainPanel);
      await screen.findByText("memory_api_key = memory api value");

      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, "memory.entry.created", {
        runId: "run-created-1",
        memoryEntry: {
          id: "memory-stream-created-1",
          scope: "session",
          operation: "set",
          key: "memory_stream_key",
          value: "memory stream value",
        },
      });

      expectWorkspaceStreamInvalidations([
        "useGetWorkspaceRunMemory",
        "useGetWorkspaceRunDetail",
        "useGetWorkspaceRunEvents",
      ]);
      expectOnlyWorkspaceStreamRefetches([
        mockRefetchWorkspaceRunMemory,
        mockRefetchWorkspaceRunDetail,
        mockRefetchWorkspaceRunEvents,
      ]);
      expectMainConversationPrimary(mainPanel);
      expectInspectorTabSelected(inspectorPanel, "Memory");
      expect(
        screen.getByText("memory_api_key = memory api value"),
      ).toBeVisible();
    });

    it("refetches trace detail, trace summary, and topbar for trace stream events without resetting activeTab", async () => {
      render(<AgentWorkspacePage />);

      const mainPanel = await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();
      const { inspectorPanel } = selectInspectorTab("Trace");
      expectMainConversationPrimary(mainPanel);
      expect(
        within(inspectorPanel).getByText("Trace API summary"),
      ).toBeInTheDocument();

      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, "trace.event.created", {
        runId: "run-created-1",
        traceEvent: {
          id: "trace-stream-active-tab-1",
          timestamp: "2026-01-03T12:05:00Z",
          laneId: "trace",
          level: "info",
          title: "Streamed trace event",
          message: "Trace event should refetch data only",
        },
      });

      expectWorkspaceStreamInvalidations([
        "useGetWorkspaceRunTrace",
        "useGetWorkspaceRunTraceSummary",
        "useGetWorkspaceRunTopBar",
      ]);
      expectOnlyWorkspaceStreamRefetches([
        mockRefetchWorkspaceRunTrace,
        mockRefetchWorkspaceRunTraceSummary,
        mockRefetchWorkspaceRunTopBar,
      ]);
      expectMainConversationPrimary(mainPanel);
      expectInspectorTabSelected(inspectorPanel, "Trace");
      expect(
        within(inspectorPanel).getByText("Trace API summary"),
      ).toBeInTheDocument();
    });

    it("keeps a resized non-overview inspector stable while persisted-run trace stream events refetch only affected data", async () => {
      mockUseGetWorkspaceRunMessages.mockImplementation(
        (params: { runId?: string }, options?: { enabled?: boolean }) => ({
          data:
            params.runId === "run-persisted-1" && options?.enabled !== false
              ? {
                  items: [
                    buildWorkspaceRunMessage({
                      id: "message-persisted-conversation",
                      text: "Persisted conversation content",
                    }),
                  ],
                  nextCursor: null,
                }
              : undefined,
          isLoading: false,
          error: null,
          refetch: mockRefetchWorkspaceRunMessages,
        }),
      );

      setMockConversationMessages([
        buildWorkspaceRunMessage({
          id: "message-persisted-conversation",
          sessionId: "persisted-1",
          text: "Persisted conversation content",
        }) as ConversationMessage,
      ]);

      await setupPersistedWorkspaceSession();

      const mainPanel = screen.getByTestId("workspace-run-detail");
      const source = await getActiveMockEventSource();
      const { inspectorPanel } = selectInspectorTab("Trace");
      expectMainConversationPrimary(mainPanel);
      expect(
        within(mainPanel).getByText("Persisted conversation content"),
      ).toBeInTheDocument();
      expect(
        within(inspectorPanel).getByText("Trace API summary"),
      ).toBeInTheDocument();

      resizeInspectorPanelTo(460);
      await waitFor(() =>
        expect(getInspectorPanel()).toHaveStyle("width: 460px"),
      );
      const preservedInspectorWidth = getInspectorPanel().style.width;
      expect(preservedInspectorWidth).toBe("460px");
      expectMainConversationPrimary(mainPanel);
      expect(
        within(mainPanel).getByText("Persisted conversation content"),
      ).toBeInTheDocument();

      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, "trace.event.created", {
        runId: "run-persisted-1",
        traceEvent: {
          id: "trace-stream-resized-inspector-1",
          timestamp: "2026-01-03T12:05:00Z",
          laneId: "trace",
          level: "info",
          title: "Streamed trace event",
          message: "Trace event should refetch persisted trace data only",
        },
      });

      expectWorkspaceStreamInvalidations(
        [
          "useGetWorkspaceRunTrace",
          "useGetWorkspaceRunTraceSummary",
          "useGetWorkspaceRunTopBar",
        ],
        "run-persisted-1",
      );
      expectOnlyWorkspaceStreamRefetches([
        mockRefetchWorkspaceRunTrace,
        mockRefetchWorkspaceRunTraceSummary,
        mockRefetchWorkspaceRunTopBar,
      ]);
      expect(mockQueryClient.setQueriesData).toHaveBeenCalledWith(
        { queryKey: ["useGetWorkspaceRunMessages", expect.any(String)] },
        expect.any(Function),
      );
      expectInspectorTabSelected(getInspectorPanel(), "Trace");
      expect(getInspectorPanel().style.width).toBe(preservedInspectorWidth);
      expectMainConversationPrimary(mainPanel);
      expect(
        within(mainPanel).getByText("Persisted conversation content"),
      ).toBeInTheDocument();
    });

    it("refetches guardrails, run detail, and topbar only for guardrail stream events without resetting activeTab", async () => {
      render(<AgentWorkspacePage />);

      const mainPanel = await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();
      const { inspectorPanel } = selectInspectorTab("Guardrails");
      expectMainConversationPrimary(mainPanel);
      expect(
        within(inspectorPanel).getByText("Guardrails API check"),
      ).toBeInTheDocument();

      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, "guardrail.check.updated", {
        runId: "run-created-1",
        guardrailCheck: {
          id: "guardrail-stream-active-tab-1",
          name: "Streamed guardrail check",
          status: "pass",
          detail: "Guardrail event should refetch data only",
        },
      });

      expectWorkspaceStreamInvalidations([
        "useGetWorkspaceRunGuardrails",
        "useGetWorkspaceRunDetail",
        "useGetWorkspaceRunTopBar",
      ]);
      expectOnlyWorkspaceStreamRefetches([
        mockRefetchWorkspaceRunGuardrails,
        mockRefetchWorkspaceRunDetail,
        mockRefetchWorkspaceRunTopBar,
      ]);
      expectMainConversationPrimary(mainPanel);
      expectInspectorTabSelected(inspectorPanel, "Guardrails");
      expect(
        within(inspectorPanel).getByText("Guardrails API check"),
      ).toBeInTheDocument();
    });

    it("refetches ops and topbar only for ops stream events without resetting activeTab", async () => {
      render(<AgentWorkspacePage />);

      const mainPanel = await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();
      const { inspectorPanel } = selectInspectorTab("Ops");
      expectMainConversationPrimary(mainPanel);
      expect(
        within(inspectorPanel).getByText("Ops API eval"),
      ).toBeInTheDocument();

      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, "ops.metric.updated", {
        runId: "run-created-1",
        metric: {
          id: "ops-stream-active-tab-1",
          name: "latency",
          value: 312,
          unit: "ms",
          status: "pass",
          recordedAt: "12:05",
        },
      });

      expectWorkspaceStreamInvalidations([
        "useGetWorkspaceRunOps",
        "useGetWorkspaceRunTopBar",
      ]);
      expectOnlyWorkspaceStreamRefetches([
        mockRefetchWorkspaceRunOps,
        mockRefetchWorkspaceRunTopBar,
      ]);
      expectMainConversationPrimary(mainPanel);
      expectInspectorTabSelected(inspectorPanel, "Ops");
      expect(
        within(inspectorPanel).getByText("Ops API eval"),
      ).toBeInTheDocument();
    });

    it("keeps page-level trace console UI state stable while data-only stream events refetch", async () => {
      render(<AgentWorkspacePage />);

      const mainPanel = await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();

      expectMainConversationPrimary(mainPanel);
      openRawTraceConsoleTab();
      await waitFor(expectRawTraceConsoleTabSelected);

      resizeTraceConsoleTo(312);
      expectTraceConsoleExpandedAtHeight("312px");
      const traceConsoleHeightElement = getTraceConsoleHeightElement();
      const preservedHeight = traceConsoleHeightElement.style.height;

      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, "trace.event.created", {
        runId: "run-created-1",
        traceEvent: {
          id: "trace-stream-created-1",
          timestamp: "2026-01-03T12:05:00Z",
          laneId: "trace",
          level: "info",
          title: "Streamed trace event",
          message: "Streamed trace event only refreshes trace data",
        },
      });

      expectMainConversationPrimary(mainPanel);
      expectRawTraceConsoleTabSelected();
      expectTraceConsoleExpandedAtHeight(preservedHeight);
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunTrace", "run-created-1"],
      });
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunTraceSummary", "run-created-1"],
      });
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunTopBar", "run-created-1"],
      });
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceUserUsageWindow", "flow-1", null, 24],
      });
      expect(mockRefetchWorkspaceRunTrace).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunTraceSummary).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();

      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, "guardrail.check.updated", {
        runId: "run-created-1",
        guardrailCheck: {
          id: "guardrail-stream-updated-1",
          name: "Streamed guardrail update",
          status: "pass",
          detail: "Guardrail stream event only refreshes guardrail data",
        },
      });

      expectMainConversationPrimary(mainPanel);
      expectRawTraceConsoleTabSelected();
      expectTraceConsoleExpandedAtHeight(preservedHeight);
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunGuardrails", "run-created-1"],
      });
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunDetail", "run-created-1"],
      });
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunTopBar", "run-created-1"],
      });
      expect(mockRefetchWorkspaceRunGuardrails).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();

      clearWorkspaceStreamRefetchMocks();
      await emitWorkspaceStreamEvent(source, "ops.metric.updated", {
        runId: "run-created-1",
        metric: {
          id: "ops-stream-updated-1",
          name: "latency",
          value: 312,
          unit: "ms",
          status: "pass",
          recordedAt: "12:05",
        },
      });

      expectMainConversationPrimary(mainPanel);
      expectRawTraceConsoleTabSelected();
      expectTraceConsoleExpandedAtHeight(preservedHeight);
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunOps", "run-created-1"],
      });
      expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunTopBar", "run-created-1"],
      });
      expect(mockRefetchWorkspaceRunOps).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();
      expect(mockQueryClient.setQueriesData).toHaveBeenCalledWith(
        { queryKey: ["useGetWorkspaceRunMessages", expect.any(String)] },
        expect.any(Function),
      );
    });
  });

  it("keeps a collapsed page-level trace console collapsed across trace stream refreshes", async () => {
    render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();
    const traceConsole = openRawTraceConsoleTab();
    await waitFor(expectRawTraceConsoleTabSelected);

    fireEvent.click(
      within(traceConsole).getByRole("button", {
        name: "Collapse trace console",
      }),
    );
    expect(
      within(traceConsole).getByRole("button", {
        name: "Expand trace console",
      }),
    ).toBeInTheDocument();
    expect(getTraceConsoleHeightElement()).toHaveStyle({ height: "56px" });

    clearWorkspaceStreamRefetchMocks();
    await emitWorkspaceStreamEvent(source, "trace.event.created", {
      runId: "run-created-1",
      traceEvent: {
        id: "trace-stream-collapsed-1",
        timestamp: "2026-01-03T12:06:00Z",
        laneId: "trace",
        level: "info",
        title: "Collapsed trace stream event",
        message: "Collapsed trace stream event only refreshes data",
      },
    });

    expectMainConversationPrimary(mainPanel);
    expect(
      within(traceConsole).getByRole("button", {
        name: "Expand trace console",
      }),
    ).toBeInTheDocument();
    expect(getTraceConsoleHeightElement()).toHaveStyle({ height: "56px" });
    expect(mockRefetchWorkspaceRunTrace).toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTraceSummary).toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();

    fireEvent.click(
      within(traceConsole).getByRole("button", {
        name: "Expand trace console",
      }),
    );

    expectMainConversationPrimary(mainPanel);
    expectRawTraceConsoleTabSelected();
  });

  it("ignores stale and malformed stream events without mutating active page state", async () => {
    render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();
    openRawTraceConsoleTab();
    await waitFor(expectRawTraceConsoleTabSelected);
    resizeTraceConsoleTo(312);
    expectTraceConsoleExpandedAtHeight("312px");
    const preservedHeight = getTraceConsoleHeightElement().style.height;

    clearWorkspaceStreamRefetchMocks();
    await emitWorkspaceStreamEvent(source, "trace.event.created", {
      runId: "run-stale-1",
      traceEvent: {
        id: "trace-stale-1",
        timestamp: "2026-01-03T12:07:00Z",
        laneId: "trace",
        level: "warning",
        title: "Stale streamed trace event",
        message: "Stale streamed trace event should not append",
      },
    });

    expectMainConversationPrimary(mainPanel);
    expectRawTraceConsoleTabSelected();
    expectTraceConsoleExpandedAtHeight(preservedHeight);
    expect(
      within(getTraceConsoleBar()).queryByText(
        "Stale streamed trace event should not append",
      ),
    ).not.toBeInTheDocument();
    expect(mockQueryClient.invalidateQueries).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTrace).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTraceSummary).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunGuardrails).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunOps).not.toHaveBeenCalled();

    clearWorkspaceStreamRefetchMocks();
    await act(async () => {
      source.emitMessage("{not-valid-json", "trace.event.created");
    });

    expectMainConversationPrimary(mainPanel);
    expectRawTraceConsoleTabSelected();
    expectTraceConsoleExpandedAtHeight(preservedHeight);
    expect(mockQueryClient.invalidateQueries).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTrace).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTraceSummary).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunGuardrails).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunOps).not.toHaveBeenCalled();
  });

  it.each([
    "session.promoted",
    "session.renamed",
    "session.deleted",
    "session.archived",
  ])(
    "handles %s by reconciling complete session lifecycle payloads locally",
    async (eventType) => {
      mockGetSharedWorkspaceSessions.mockResolvedValue(
        buildSharedSessionsResponse([
          buildSharedSession("stream-session", "Streamed Session", {
            runId: "run-streamed-session",
            status: "RUNNING",
          }),
        ]),
      );

      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const source = await getActiveMockEventSource();
      mockGetSharedWorkspaceSessions.mockClear();

      await emitWorkspaceStreamEvent(source, eventType, {
        session: {
          id: "stream-session",
          title: "Streamed Session",
          agentName: "Stream agent",
          timeLabel: "now",
          runId: "run-streamed-session",
          status: "RUNNING",
        },
      });

      expect(mockGetSharedWorkspaceSessions).not.toHaveBeenCalled();
      if (eventType === "session.deleted" || eventType === "session.archived") {
        expect(querySessionButton("Streamed Session")).toBeUndefined();
      } else {
        expect(await findSessionButton("Streamed Session")).toBeInTheDocument();
      }
    },
  );

  it("refetches shared sessions for session lifecycle events without complete session payloads", async () => {
    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();
    mockGetSharedWorkspaceSessions.mockClear();

    await emitWorkspaceStreamEvent(source, "session.renamed", {
      session: { id: "partial-session" },
    });

    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });
  });

  it("preserves existing session status when a minimal rename payload omits status", async () => {
    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();

    await emitWorkspaceStreamEvent(source, "session.promoted", {
      session: {
        id: "stream-session",
        title: "Streamed Session",
        agentName: "Stream agent",
        timeLabel: "now",
        runId: "run-created-1",
        status: "RUNNING",
      },
    });

    expect(
      (await findSessionButton("Streamed Session")).querySelector("span"),
    ).toHaveStyle({ backgroundColor: "#2e6bf0" });

    await emitWorkspaceStreamEvent(source, "session.renamed", {
      session: {
        id: "stream-session",
        title: "Renamed Session",
        run_id: "run-created-1",
      },
    });

    expect(querySessionButton("Streamed Session")).toBeUndefined();
    expect(
      (await findSessionButton("Renamed Session")).querySelector("span"),
    ).toHaveStyle({ backgroundColor: "#2e6bf0" });
  });

  it("ignores unknown event names and malformed JSON without clearing existing UI state", async () => {
    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();
    expect(
      screen.getAllByText("API workspace run detail").length,
    ).toBeGreaterThan(0);

    await act(async () => {
      source.emitMessage({ type: "workspace.unknown", runId: "run-created-1" });
      source.emitMessage("{not-valid-json", "run.status.updated");
    });

    expect(
      screen.getAllByText("API workspace run detail").length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByText("RUNNING").length).toBeGreaterThan(0);
  });

  it("exposes a non-blocking stream warning state when EventSource errors", async () => {
    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();
    const workspaceRoot = screen.getByTestId(
      "agent-workspace-layout-row",
    ).parentElement;

    await act(async () => {
      source.emitError();
    });

    expect(source.closeCalls).toBe(1);
    expect(workspaceRoot).toHaveAttribute(
      "data-workspace-run-stream-status",
      "error",
    );
    expect(workspaceRoot).toHaveAttribute(
      "data-workspace-run-stream-error",
      "Workspace run stream disconnected; retrying.",
    );
    expect(
      screen.getAllByText("API workspace run detail").length,
    ).toBeGreaterThan(0);
  });

  it("keeps the MainPanel conversation primary and enables bottom Timeline trace queries", async () => {
    render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();

    expectMainConversationPrimary(mainPanel);
    expectWorkspaceQueryCall(mockUseGetWorkspaceRunTrace, {
      runId: "run-created-1",
      enabled: false,
    });
    expectWorkspaceQueryCall(mockUseGetWorkspaceRunTrace, {
      runId: "run-created-1",
      enabled: true,
    });
  });

  it("keeps the MainPanel conversation primary while the bottom Guardrails drawer loads guardrails", async () => {
    render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();
    const traceConsole = screen.getByTestId("trace-console-bar");

    fireEvent.click(
      within(traceConsole).getByRole("button", {
        name: "Open Guardrails tab",
      }),
    );

    await waitFor(() => {
      expectMainConversationPrimary(mainPanel);
      expect(
        within(mainPanel).queryByTestId("main-guardrails-panel"),
      ).not.toBeInTheDocument();
      expect(
        within(traceConsole).getByText("Guardrails API check"),
      ).toBeInTheDocument();
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunGuardrails, {
        runId: "run-created-1",
        enabled: false,
      });
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunGuardrails, {
        runId: "run-created-1",
        enabled: true,
      });
    });
  });

  it("uses non-empty guardrails data over run detail fallback in the bottom Guardrails tab", async () => {
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: params.runId,
                guardrails: { passed: 1, total: 1, status: "warning" },
                guardrailChecks: [
                  {
                    id: "detail-fallback-check",
                    name: "Detail fallback guardrail check",
                    status: "warning",
                    detail: "Detail fallback should not render",
                  },
                ],
                guardrailEvents: [
                  {
                    id: "detail-fallback-event",
                    timestamp: "12:01",
                    checkId: "detail-check",
                    status: "warning",
                    message: "Detail fallback event should not render",
                  },
                ],
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const traceConsole = screen.getByTestId("trace-console-bar");
    fireEvent.click(
      within(traceConsole).getByRole("button", {
        name: "Open Guardrails tab",
      }),
    );

    await waitFor(() => {
      expect(
        within(traceConsole).getByText("Guardrails API check"),
      ).toBeInTheDocument();
    });
    expect(
      within(traceConsole).queryByText("Detail fallback guardrail check"),
    ).not.toBeInTheDocument();
    expect(
      within(traceConsole).queryByText(
        "Detail fallback event should not render",
      ),
    ).not.toBeInTheDocument();
  });

  it("falls back to run detail guardrail fields when the bottom guardrails response is empty", async () => {
    mockUseGetWorkspaceRunGuardrails.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            summary: { passed: 0, total: 0, status: "pass" },
            checks: [],
            events: [],
          },
          mockRefetchWorkspaceRunGuardrails,
        ),
    );
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: params.runId,
                guardrails: { passed: 3, total: 4, status: "warning" },
                guardrailChecks: [
                  {
                    id: "detail-fallback-check",
                    name: "Detail fallback guardrail check",
                    status: "warning",
                    detail: "Detail fallback renders when API is empty",
                  },
                ],
                guardrailEvents: [
                  {
                    id: "detail-fallback-event",
                    timestamp: "12:02",
                    checkId: "detail-check",
                    status: "warning",
                    message: "Detail fallback guardrail event",
                  },
                ],
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const traceConsole = screen.getByTestId("trace-console-bar");
    fireEvent.click(
      within(traceConsole).getByRole("button", {
        name: "Open Guardrails tab",
      }),
    );

    await waitFor(() => {
      expect(
        within(traceConsole).getByText("Detail fallback guardrail check"),
      ).toBeInTheDocument();
    });
    expect(
      within(traceConsole).getByText(
        "Detail fallback renders when API is empty",
      ),
    ).toBeInTheDocument();
    expect(
      within(traceConsole).getByText("Detail fallback guardrail event"),
    ).toBeInTheDocument();
    expect(
      within(traceConsole).queryByText("Guardrails API check"),
    ).not.toBeInTheDocument();
  });

  it("keeps the Inspector Guardrails tab active while the bottom Guardrails drawer changes", async () => {
    render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();
    const inspectorPanel = getInspectorPanel();
    fireEvent.click(
      within(inspectorPanel).getByRole("tab", { name: "Guardrails" }),
    );

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByRole("tab", { name: "Guardrails" }),
      ).toHaveAttribute("aria-selected", "true");
      expect(mockUseGetWorkspaceRunGuardrails).toHaveBeenCalledWith(
        expect.objectContaining({ runId: "run-created-1" }),
        expect.objectContaining({ enabled: true, retry: false }),
      );
    });
    expectMainConversationPrimary(mainPanel);

    const traceConsole = screen.getByTestId("trace-console-bar");
    fireEvent.click(
      within(traceConsole).getByRole("button", {
        name: "Open Guardrails tab",
      }),
    );

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByRole("tab", { name: "Guardrails" }),
      ).toHaveAttribute("aria-selected", "true");
      expect(
        screen.queryByTestId("main-guardrails-panel"),
      ).not.toBeInTheDocument();
      expect(
        within(traceConsole).getByText("Guardrails API event"),
      ).toBeInTheDocument();
    });
  });

  it("keeps overview selected while bottom Retries renders ops latency, trace retry groups, and ops metric precedence", async () => {
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: params.runId,
                metrics: [
                  {
                    id: "detail-retries",
                    name: "retry_count",
                    value: 2,
                    unit: null,
                  },
                  {
                    id: "detail-events",
                    name: "event_count",
                    value: 11,
                    unit: null,
                  },
                ],
                latencySamples: [
                  { timestamp: "detail-latency", p50Ms: 10, p95Ms: 20 },
                ],
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );
    mockUseGetWorkspaceRunOps.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            items: [
              {
                id: "ops-retry-count",
                name: "retry_count",
                value: 7,
                unit: null,
                status: "pass",
                recordedAt: "12:05",
              },
              {
                id: "ops-spike-count",
                name: "spike_count",
                value: 3,
                unit: null,
                status: "warning",
                recordedAt: "12:05",
              },
            ],
            opsEvalMetrics: [
              {
                id: "ops-eval-retries",
                name: "Ops retries eval",
                score: 0.88,
                threshold: 0.8,
                status: "pass",
              },
            ],
            opsSignals: [
              {
                id: "ops-signal-retries",
                label: "Ops retries signal",
                value: "watching",
              },
            ],
            latencySamples: [
              { timestamp: "12:05", p50Ms: 210, p95Ms: 410 },
              { timestamp: "12:06", p50Ms: 230, p95Ms: 530 },
            ],
            regressionWatch: {
              openCount: 1,
              label: "Ops retries regression watch",
              trendPoints: [1, 2, 3],
            },
            computedAt: "2026-01-03T12:05:00Z",
          },
          mockRefetchWorkspaceRunOps,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            lanes: [{ id: "trace-lane-retries", label: "Trace retries lane" }],
            segments: [
              {
                id: "trace-segment-retries",
                left: 1,
                top: 1,
                width: 10,
                height: 8,
                tone: "blue",
              },
            ],
            rawEvents: [],
            retryGroups: [
              {
                id: "trace-retry-group-api",
                label: "Trace API retry group",
                reason: "tool timeout",
                count: 4,
                events: [
                  { id: "retry-event-1", message: "retry event 1" },
                  { id: "retry-event-2", message: "retry event 2" },
                ],
              },
            ],
          },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();
    const traceConsole = screen.getByTestId("trace-console-bar");
    fireEvent.click(
      within(traceConsole).getByRole("button", {
        name: "Open Retries / latency tab",
      }),
    );

    await waitFor(() => {
      expectMainConversationPrimary(mainPanel);
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunOps, {
        runId: "run-created-1",
        enabled: false,
      });
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunOps, {
        runId: "run-created-1",
        enabled: true,
      });
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunTrace, {
        runId: "run-created-1",
        enabled: true,
      });
      expect(within(traceConsole).getByText("12:05")).toBeInTheDocument();
      expect(within(traceConsole).getByText("410ms")).toBeInTheDocument();
      expect(within(traceConsole).getByText("12:06")).toBeInTheDocument();
      expect(within(traceConsole).getByText("530ms")).toBeInTheDocument();
      expect(
        within(traceConsole).getByText("Trace API retry group"),
      ).toBeInTheDocument();
      expect(
        within(traceConsole).getByText("tool timeout"),
      ).toBeInTheDocument();
    });
    expect(
      within(traceConsole).queryByText("detail-latency"),
    ).not.toBeInTheDocument();
    const retryMetricCard = within(traceConsole)
      .getByText("retries")
      .closest("div");
    expect(retryMetricCard).not.toBeNull();
    expect(within(retryMetricCard!).getByText("7")).toBeInTheDocument();

    const inspectorPanel = getInspectorPanel();
    fireEvent.click(within(inspectorPanel).getByRole("tab", { name: "Trace" }));
    await waitFor(() => {
      expect(
        within(inspectorPanel).getByRole("tab", { name: "Trace" }),
      ).toHaveAttribute("aria-selected", "true");
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunTrace, {
        runId: "run-created-1",
        enabled: true,
      });
    });
    expect(screen.queryByTestId("main-trace-panel")).not.toBeInTheDocument();

    fireEvent.click(within(inspectorPanel).getByRole("tab", { name: "Ops" }));
    await waitFor(() => {
      expect(
        within(inspectorPanel).getByRole("tab", { name: "Ops" }),
      ).toHaveAttribute("aria-selected", "true");
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunOps, {
        runId: "run-created-1",
        enabled: true,
      });
    });
    expect(
      within(inspectorPanel).getByText("Ops retries eval"),
    ).toBeInTheDocument();
    expect(
      within(inspectorPanel).getByText("Ops retries signal"),
    ).toBeInTheDocument();
    expect(
      within(inspectorPanel).getByText("Ops retries regression watch"),
    ).toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText("Latency spike (5m)"),
    ).not.toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText("Cost trajectory"),
    ).not.toBeInTheDocument();
    expect(screen.queryByTestId("main-ops-panel")).not.toBeInTheDocument();
    expectMainConversationPrimary(mainPanel);
  });

  it("falls back to run detail retry metrics when bottom Retries has no ops or retry-group count", async () => {
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: params.runId,
                metrics: [
                  {
                    id: "detail-retries",
                    name: "retry_count",
                    value: 2,
                    unit: null,
                  },
                ],
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );
    mockUseGetWorkspaceRunOps.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            items: [],
            opsEvalMetrics: [],
            opsSignals: [],
            latencySamples: [],
            regressionWatch: {
              openCount: 0,
              label: "No regression watch",
              trendPoints: [],
            },
            computedAt: "2026-01-03T12:06:00Z",
          },
          mockRefetchWorkspaceRunOps,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { lanes: [], segments: [], rawEvents: [], retryGroups: [] },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const traceConsole = screen.getByTestId("trace-console-bar");
    fireEvent.click(
      within(traceConsole).getByRole("button", {
        name: "Open Retries / latency tab",
      }),
    );

    await waitFor(() => {
      const retryMetricCard = within(traceConsole)
        .getByText("retries")
        .closest("div");
      expect(retryMetricCard).not.toBeNull();
      expect(within(retryMetricCard!).getByText("2")).toBeInTheDocument();
    });
  });

  it("normalizes retry-group fallbacks and invalid ops metrics for bottom Retries", async () => {
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: params.runId,
                metrics: [
                  { id: "detail-retries", name: "retry_count", value: 2 },
                ],
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );
    mockUseGetWorkspaceRunOps.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            summary: {
              retry_count: Number.NaN,
              spike_count: Number.NaN,
              budget_used_label: undefined,
            },
            items: [
              {
                id: "ops-invalid-retry",
                name: "retry_count",
                value: Number.NaN,
                unit: null,
                status: null,
                recordedAt: "12:07",
              },
            ],
            opsEvalMetrics: [],
            opsSignals: [],
            latencySamples: [
              {
                timestamp: "invalid-latency",
                p50Ms: Number.NaN,
                p95Ms: Number.NaN,
              },
            ],
            regressionWatch: {
              openCount: 0,
              label: "Invalid metrics regression watch",
              trendPoints: [],
            },
            computedAt: "2026-01-03T12:07:00Z",
          },
          mockRefetchWorkspaceRunOps,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            lanes: [],
            segments: [],
            rawEvents: [],
            retryGroups: [{ id: "retry-group-missing-fields" }],
          },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const traceConsole = screen.getByTestId("trace-console-bar");
    fireEvent.click(
      within(traceConsole).getByRole("button", {
        name: "Open Retries / latency tab",
      }),
    );

    await waitFor(() => {
      expect(
        within(traceConsole).getByText("Retry group 1"),
      ).toBeInTheDocument();
      expect(
        within(traceConsole).getByText("invalid-latency"),
      ).toBeInTheDocument();
      const retryMetricCard = within(traceConsole)
        .getByText("retries")
        .closest("div");
      expect(retryMetricCard).not.toBeNull();
      expect(within(retryMetricCard!).getByText("2")).toBeInTheDocument();
    });
    const groupCard = within(traceConsole)
      .getByText("Retry group 1")
      .closest(".rounded");
    expect(groupCard).not.toBeNull();
    const groupCardElement = groupCard as HTMLElement;
    expect(within(groupCardElement).getByText("0")).toBeInTheDocument();
    expect(
      within(groupCardElement).queryByText("events"),
    ).not.toBeInTheDocument();
    expect(traceConsole).not.toHaveTextContent("NaN");
    expect(traceConsole).not.toHaveTextContent("undefined");
  });

  it("keeps overview selected and enables workspace run events plus trace fallback when the raw trace console tab opens", async () => {
    render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();
    const contentRow = screen.getByTestId("agent-workspace-content-row");
    const inspectorPanel = contentRow.querySelector("aside");
    if (!inspectorPanel) throw new Error("Inspector panel not found");
    mockUseGetWorkspaceRunTrace.mockClear();
    fireEvent.click(
      within(screen.getByTestId("trace-console-bar")).getByRole("button", {
        name: "Open Raw events tab",
      }),
    );

    await waitFor(() => {
      expectMainConversationPrimary(mainPanel);
      expect(
        within(inspectorPanel).getByRole("tab", { name: "Overview" }),
      ).toHaveAttribute("aria-selected", "true");
      expect(mockUseGetWorkspaceRunEvents).toHaveBeenCalledWith(
        { runId: "run-created-1", limit: 100 },
        { enabled: true, retry: false },
      );
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunTrace, {
        runId: "run-created-1",
        enabled: true,
      });
    });
  });

  it("prefers normalized workspace run event rows over trace raw events", async () => {
    mockUseGetWorkspaceRunEvents.mockImplementation(
      (
        params: { runId?: string; limit?: number },
        options?: { enabled?: boolean },
      ) =>
        buildPanelQueryResult(
          params,
          options,
          {
            events: [
              {
                id: "workspace-event-normalized",
                runId: "run-created-1",
                sequence: 1,
                type: "workspace.normalized",
                eventType: "workspace.event_type",
                actor: "agent",
                summary: "Normalized workspace event",
                message: "Normalized message fallback",
                timestamp: "12:05",
                createdAt: "2026-01-03T12:05:00Z",
                level: "warning",
                payload: {},
              },
            ],
            items: [
              {
                id: "workspace-event-item",
                runId: "run-created-1",
                sequence: 2,
                eventType: "workspace.item",
                summary: "Items fallback event",
                createdAt: "2026-01-03T12:06:00Z",
                level: "info",
                payload: {},
              },
            ],
          },
          mockRefetchWorkspaceRunEvents,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(
      within(screen.getByTestId("trace-console-bar")).getByRole("button", {
        name: "Open Raw events tab",
      }),
    );

    const traceConsole = screen.getByTestId("trace-console-bar");
    await waitFor(() => {
      expect(
        within(traceConsole).getByText("Normalized workspace event"),
      ).toBeInTheDocument();
    });
    expect(
      within(traceConsole).getByText("workspace.normalized"),
    ).toBeInTheDocument();
    expect(
      within(traceConsole).queryByText("Trace API raw detail"),
    ).not.toBeInTheDocument();
  });

  it("renders exactly the API summary timeline rows in the inspector trace section", async () => {
    mockUseGetWorkspaceRunTraceSummary.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            timeline: [
              {
                id: "summary-returned-row-1",
                time: "12:10",
                title: "Summary returned row one",
                detail: "Summary returned detail one",
                tone: "green",
              },
              {
                id: "summary-returned-row-2",
                time: "12:11",
                title: "Summary returned row two",
                detail: "Summary returned detail two",
                tone: "blue",
              },
            ],
          },
          mockRefetchWorkspaceRunTraceSummary,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            lanes: [],
            segments: [],
            rawEvents: [
              {
                id: "raw-event-hidden-by-summary",
                timestamp: "12:09",
                title: "Hidden raw timeline row",
                message: "Hidden raw detail",
                level: "info",
              },
            ],
            retryGroups: [],
          },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const { inspectorPanel } = selectInspectorTab("Trace");

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByText("Summary returned row one"),
      ).toBeInTheDocument();
      expect(
        within(inspectorPanel).getByText("Summary returned row two"),
      ).toBeInTheDocument();
    });
    expect(
      within(inspectorPanel).queryAllByText(/Summary returned row/),
    ).toHaveLength(2);
    expect(
      within(inspectorPanel).queryByText("Hidden raw detail"),
    ).not.toBeInTheDocument();
  });

  it("renders the trace empty state when API summary and detail are empty", async () => {
    mockUseGetWorkspaceRunTraceSummary.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { timeline: [], handoff: {}, replayAvailable: false },
          mockRefetchWorkspaceRunTraceSummary,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { lanes: [], segments: [], rawEvents: [], retryGroups: [] },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const { inspectorPanel } = selectInspectorTab("Trace");

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByText("No trace events recorded."),
      ).toBeInTheDocument();
    });
    expect(
      within(inspectorPanel).queryByText("Trace event"),
    ).not.toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText("Untitled trace item"),
    ).not.toBeInTheDocument();
  });

  it("renders /trace/summary timeline rows with backend-shaped fields", async () => {
    mockUseGetWorkspaceRunTraceSummary.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            timeline: [
              {
                id: "backend-summary-row",
                sequence: 1,
                created_at: "2026-06-11T10:15:30Z",
                event_type: "trace.event.created",
                actor: "planner",
                summary: "Planner selected a retrieval step",
                level: "warning",
                status: "running",
              },
              {
                id: "backend-completed-row",
                createdAt: "2026-06-11T10:16:00Z",
                eventType: "run.completed",
                status: "completed",
              },
            ],
            handoff: {},
            replayAvailable: false,
          },
          mockRefetchWorkspaceRunTraceSummary,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            lanes: [],
            segments: [],
            rawEvents: [
              {
                id: "raw-fallback-row",
                timestamp: "10:17",
                laneId: "trace.raw",
                level: "info",
                message: "Raw fallback should not replace summary timeline",
              },
            ],
            retryGroups: [],
          },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const { inspectorPanel } = selectInspectorTab("Trace");

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByText("trace.event.created"),
      ).toBeInTheDocument();
    });
    expect(
      within(inspectorPanel).getByText("Planner selected a retrieval step"),
    ).toBeInTheDocument();
    expect(
      within(inspectorPanel).getByText("2026-06-11T10:15:30Z"),
    ).toBeInTheDocument();
    expect(
      within(inspectorPanel).getByText("run.completed"),
    ).toBeInTheDocument();
    expect(within(inspectorPanel).getByText("completed")).toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText(
        "Raw fallback should not replace summary timeline",
      ),
    ).not.toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText("Untitled trace item"),
    ).not.toBeInTheDocument();
  });

  it("filters trace summary timeline items without title, detail, time, or message", async () => {
    mockUseGetWorkspaceRunTraceSummary.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            timeline: [
              { id: "empty-summary-row", tone: "blue" },
              {
                id: "displayable-summary-row",
                tone: "green",
                title: "Displayable trace summary row",
                detail: "Displayable trace summary detail",
              },
            ],
            handoff: {},
          },
          mockRefetchWorkspaceRunTraceSummary,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { lanes: [], segments: [], rawEvents: [], retryGroups: [] },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const { inspectorPanel } = selectInspectorTab("Trace");

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByText("Displayable trace summary row"),
      ).toBeInTheDocument();
    });
    expect(
      within(inspectorPanel).queryByText("empty-summary-row"),
    ).not.toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText("Untitled trace item"),
    ).not.toBeInTheDocument();
  });

  it("filters raw trace events without a usable lane, title, message, or summary", async () => {
    mockUseGetWorkspaceRunTraceSummary.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { timeline: [], handoff: {}, replayAvailable: false },
          mockRefetchWorkspaceRunTraceSummary,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            lanes: [],
            segments: [],
            rawEvents: [
              { id: "empty-raw-event", timestamp: "12:13", level: "info" },
              {
                id: "displayable-raw-event",
                timestamp: "12:14",
                laneId: "trace.displayable",
                level: "info",
                summary: "Displayable raw trace summary",
              },
            ],
            retryGroups: [],
          },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const { inspectorPanel } = selectInspectorTab("Trace");

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByText("Displayable raw trace summary"),
      ).toBeInTheDocument();
    });
    expect(
      within(inspectorPanel).queryByText("Raw trace event"),
    ).not.toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText("No event details recorded"),
    ).not.toBeInTheDocument();

    fireEvent.click(
      within(screen.getByTestId("trace-console-bar")).getByRole("button", {
        name: "Open Raw events tab",
      }),
    );
    const traceConsole = screen.getByTestId("trace-console-bar");
    expect(
      within(traceConsole).getByText("Displayable raw trace summary"),
    ).toBeInTheDocument();
    expect(
      within(traceConsole).queryByText("empty-raw-event"),
    ).not.toBeInTheDocument();
  });

  it("shows the trace empty state when every summary and raw event is undisplayable", async () => {
    mockUseGetWorkspaceRunTraceSummary.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            timeline: [{ id: "empty-summary-only", tone: "blue" }],
            handoff: {},
          },
          mockRefetchWorkspaceRunTraceSummary,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            lanes: [],
            segments: [],
            rawEvents: [{ id: "empty-raw-only", level: "info" }],
            retryGroups: [],
          },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const { inspectorPanel } = selectInspectorTab("Trace");

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByText("No trace events recorded."),
      ).toBeInTheDocument();
    });
    expect(
      within(inspectorPanel).queryByText("Raw trace event"),
    ).not.toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText("Untitled trace item"),
    ).not.toBeInTheDocument();
  });

  it("does not show static or mock trace rows in the persisted run Trace tab", async () => {
    mockUseGetWorkspaceRunTraceSummary.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { timeline: [], handoff: {}, replayAvailable: false },
          mockRefetchWorkspaceRunTraceSummary,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { lanes: [], segments: [], rawEvents: [], retryGroups: [] },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const { inspectorPanel } = selectInspectorTab("Trace");

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByText("No trace events recorded."),
      ).toBeInTheDocument();
    });
    expect(
      within(inspectorPanel).queryByText("Planner → retrieval"),
    ).not.toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText("Handoff complete"),
    ).not.toBeInTheDocument();
    expect(
      within(inspectorPanel).queryByText("Trace event"),
    ).not.toBeInTheDocument();
  });

  it("falls back from an empty API summary timeline to API detail raw events in the inspector", async () => {
    mockUseGetWorkspaceRunTraceSummary.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { timeline: [], handoff: {}, replayAvailable: false },
          mockRefetchWorkspaceRunTraceSummary,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            lanes: [],
            segments: [],
            rawEvents: [
              {
                id: "detail-raw-fallback-row",
                timestamp: "12:12",
                title: "Raw detail fallback row",
                message: "Raw detail fallback message",
                level: "warning",
              },
            ],
            retryGroups: [],
          },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const { inspectorPanel } = selectInspectorTab("Trace");

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByText("Raw detail fallback row"),
      ).toBeInTheDocument();
      expect(
        within(inspectorPanel).getByText("Raw detail fallback message"),
      ).toBeInTheDocument();
    });
    expect(
      within(inspectorPanel).queryByText("No trace events recorded."),
    ).not.toBeInTheDocument();
  });

  it("does not render repeated placeholder trace rows for empty API trace data", async () => {
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: params.runId,
                traceEvents: [
                  {
                    id: "mock-trace-event-1",
                    timestamp: "12:01",
                    laneId: "Trace event",
                    level: "info",
                    message: "Trace event",
                  },
                  {
                    id: "mock-trace-event-2",
                    timestamp: "12:02",
                    laneId: "Trace event",
                    level: "info",
                    message: "Trace event",
                  },
                ],
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );
    mockUseGetWorkspaceRunTraceSummary.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { timeline: [], handoff: {}, replayAvailable: false },
          mockRefetchWorkspaceRunTraceSummary,
        ),
    );
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          { lanes: [], segments: [], rawEvents: [], retryGroups: [] },
          mockRefetchWorkspaceRunTrace,
        ),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const { inspectorPanel } = selectInspectorTab("Trace");

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByText("No trace events recorded."),
      ).toBeInTheDocument();
    });
    expect(
      within(inspectorPanel).queryByText("Trace event"),
    ).not.toBeInTheDocument();
    expect(within(inspectorPanel).queryAllByText("Trace event")).toHaveLength(
      0,
    );
  });

  it("falls back from empty normalized events to trace raw events", async () => {
    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    mockUseGetWorkspaceRunTrace.mockClear();
    fireEvent.click(
      within(screen.getByTestId("trace-console-bar")).getByRole("button", {
        name: "Open Raw events tab",
      }),
    );

    const traceConsole = screen.getByTestId("trace-console-bar");
    await waitFor(() => {
      expect(
        within(traceConsole).getByText("Trace API raw detail"),
      ).toBeInTheDocument();
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunTrace, {
        runId: "run-created-1",
        enabled: true,
      });
    });
  });

  it("falls back from empty normalized and trace raw events to selected run trace events", async () => {
    mockUseGetWorkspaceRunTrace.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) =>
        buildPanelQueryResult(
          params,
          options,
          {
            lanes: [],
            segments: [],
            rawEvents: [],
          },
          mockRefetchWorkspaceRunTrace,
        ),
    );
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: params.runId,
                traceEvents: [
                  {
                    id: "selected-trace-event",
                    timestamp: "12:07",
                    laneId: "selected.trace",
                    level: "error",
                    message: "Selected run trace event",
                  },
                ],
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(
      within(screen.getByTestId("trace-console-bar")).getByRole("button", {
        name: "Open Raw events tab",
      }),
    );

    const traceConsole = screen.getByTestId("trace-console-bar");
    await waitFor(() => {
      expect(
        within(traceConsole).getByText("Selected run trace event"),
      ).toBeInTheDocument();
    });
    expect(
      within(traceConsole).queryByText("Trace API raw detail"),
    ).not.toBeInTheDocument();
  });

  it("does not enable run-scoped inspector tab queries without a runId", async () => {
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");

    for (const hook of [
      mockUseGetWorkspaceRunGuardrails,
      mockUseGetWorkspaceRunEvidence,
      mockUseGetWorkspaceRunTraceSummary,
      mockUseGetWorkspaceRunTrace,
      mockUseGetWorkspaceRunMemory,
      mockUseGetWorkspaceRunOps,
    ]) {
      expect(getWorkspaceQueryCalls(hook, { enabled: true })).toHaveLength(0);
    }
  });

  it("enables memory fetching only when the Memory inspector tab is active with a runId", async () => {
    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(
      within(screen.getByTestId("trace-console-bar")).getByRole("button", {
        name: "Collapse trace console",
      }),
    );

    await waitFor(() => {
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunMemory, {
        runId: "run-created-1",
        enabled: false,
      });
    });
    expect(
      getWorkspaceQueryCalls(mockUseGetWorkspaceRunMemory, { enabled: true }),
    ).toHaveLength(0);

    mockUseGetWorkspaceRunMemory.mockClear();
    const inspectorPanel = getInspectorPanel();
    fireEvent.click(
      within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
    );

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
      ).toHaveAttribute("aria-selected", "true");
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunMemory, {
        runId: "run-created-1",
        enabled: false,
      });
    });
    expect(
      getWorkspaceQueryCalls(mockUseGetWorkspaceRunMemory, { enabled: true }),
    ).toHaveLength(0);

    mockUseGetWorkspaceRunMemory.mockClear();
    fireEvent.click(
      within(inspectorPanel).getByRole("tab", { name: "Memory" }),
    );

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByRole("tab", { name: "Memory" }),
      ).toHaveAttribute("aria-selected", "true");
      expectWorkspaceQueryCall(mockUseGetWorkspaceRunMemory, {
        runId: "run-created-1",
        enabled: true,
      });
    });
  });

  describe("Inspector actions", () => {
    it("prevents duplicate memory rollback while pending and refreshes memory, detail, and mounted events after completion", async () => {
      const rollbackDeferred = createDeferred<{
        id: string;
        rolledBack: boolean;
      }>();
      mockRollbackWorkspaceRunMemory.mockReturnValueOnce(
        rollbackDeferred.promise,
      );

      setMockConversationMessages([
        buildWorkspaceRunMessage({
          id: "message-persisted-conversation",
          sessionId: "persisted-1",
          text: "Persisted conversation content",
        }) as ConversationMessage,
      ]);

      await setupPersistedWorkspaceSession();
      const inspectorPanel = getInspectorPanel();
      openRawTraceConsoleTab();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Memory" }),
      );

      await screen.findByText("memory_api_key = memory api value");
      mockQueryClient.invalidateQueries.mockClear();
      mockRefetchWorkspaceRunMemory.mockClear();
      mockRefetchWorkspaceRunDetail.mockClear();
      mockRefetchWorkspaceRunEvents.mockClear();
      mockRollbackWorkspaceRunMemory.mockClear();

      const rollbackButton = screen.getByRole("button", {
        name: "Rollback memory row",
      });
      fireEvent.click(rollbackButton);

      await waitFor(() => {
        expect(mockRollbackWorkspaceRunMemory).toHaveBeenCalledWith({
          runId: "run-persisted-1",
          memoryEntryId: "memory-row-api",
          reason: "User requested rollback from inspector",
        });
      });
      expect(mockRollbackWorkspaceRunMemory).toHaveBeenCalledTimes(1);

      await waitFor(() => {
        expect(rollbackButton).toBeDisabled();
        expect(rollbackButton).toHaveTextContent("Rolling back…");
      });

      fireEvent.click(rollbackButton);
      expect(mockRollbackWorkspaceRunMemory).toHaveBeenCalledTimes(1);

      await act(async () => {
        rollbackDeferred.resolve({ id: "memory-row-api", rolledBack: true });
        await rollbackDeferred.promise;
      });

      await waitFor(() => {
        expect(rollbackButton).toBeEnabled();
        expect(rollbackButton).toHaveTextContent("Rollback");
      });

      await waitFor(() => {
        expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
          queryKey: ["useGetWorkspaceRunMemory", "run-persisted-1"],
        });
        expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
          queryKey: ["useGetWorkspaceRunDetail", "run-persisted-1"],
        });
        expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
          queryKey: ["useGetWorkspaceRunEvents", "run-persisted-1"],
        });
        expect(mockRefetchWorkspaceRunMemory).toHaveBeenCalled();
        expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
        expect(mockRefetchWorkspaceRunEvents).toHaveBeenCalled();
      });
    });

    it("keeps the memory ledger visible and renders a section action error when rollback fails", async () => {
      mockRollbackWorkspaceRunMemory.mockRejectedValueOnce(
        new Error("Rollback denied by policy"),
      );

      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const inspectorPanel = getInspectorPanel();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Memory" }),
      );

      await screen.findByText("memory_api_key = memory api value");
      fireEvent.click(
        screen.getByRole("button", { name: "Rollback memory row" }),
      );

      expect(
        await screen.findByText("Rollback denied by policy"),
      ).toBeInTheDocument();
      expect(
        screen.getByText("memory_api_key = memory api value"),
      ).toBeInTheDocument();
      expect(mockSetErrorData).not.toHaveBeenCalledWith(
        expect.objectContaining({ title: expect.stringContaining("memory") }),
      );
    });

    it("prevents duplicate memory export while pending and downloads workspace-run-{runId}-memory.json after completion", async () => {
      if (!("createObjectURL" in URL)) {
        Object.defineProperty(URL, "createObjectURL", {
          configurable: true,
          value: jest.fn(),
        });
      }
      if (!("revokeObjectURL" in URL)) {
        Object.defineProperty(URL, "revokeObjectURL", {
          configurable: true,
          value: jest.fn(),
        });
      }
      const exportDeferred = createDeferred<{
        data: Blob;
        headers: Record<string, unknown>;
      }>();
      mockExportWorkspaceRunMemory.mockReturnValueOnce(exportDeferred.promise);
      const createObjectURL = jest
        .spyOn(URL, "createObjectURL")
        .mockReturnValue("blob:workspace-run-memory-export");
      const revokeObjectURL = jest
        .spyOn(URL, "revokeObjectURL")
        .mockImplementation(() => undefined);
      const clickAnchor = jest
        .spyOn(HTMLAnchorElement.prototype, "click")
        .mockImplementation(function (this: HTMLAnchorElement) {
          capturedAnchorDownloads.push(this.download);
        });

      try {
        render(<AgentWorkspacePage />);

        await bindDefaultSessionToWorkspaceRun();
        const inspectorPanel = getInspectorPanel();
        fireEvent.click(
          within(inspectorPanel).getByRole("tab", { name: "Memory" }),
        );

        await screen.findByText("memory_api_key = memory api value");
        const exportButton = screen.getByRole("button", {
          name: "Export memory ledger",
        });
        fireEvent.click(exportButton);

        await waitFor(() => {
          expect(mockExportWorkspaceRunMemory).toHaveBeenCalledWith({
            runId: "run-created-1",
            format: "json",
          });
        });
        expect(mockExportWorkspaceRunMemory).toHaveBeenCalledTimes(1);

        await waitFor(() => {
          expect(exportButton).toBeDisabled();
          expect(exportButton).toHaveTextContent("Exporting…");
        });

        fireEvent.click(exportButton);
        expect(mockExportWorkspaceRunMemory).toHaveBeenCalledTimes(1);

        await act(async () => {
          exportDeferred.resolve({
            data: new Blob([JSON.stringify({ items: [] })], {
              type: "application/json",
            }),
            headers: {},
          });
          await exportDeferred.promise;
        });

        await waitFor(() => {
          expect(createObjectURL).toHaveBeenCalledWith(expect.any(Blob));
          expect(clickAnchor).toHaveBeenCalled();
          expect(revokeObjectURL).toHaveBeenCalledWith(
            "blob:workspace-run-memory-export",
          );
        });
        expect(mockExportWorkspaceRun).not.toHaveBeenCalled();
        expect(capturedAnchorDownloads).toContain(
          "workspace-run-run-created-1-memory.json",
        );
        expect(
          screen.queryByText("Unable to export memory ledger."),
        ).not.toBeInTheDocument();
      } finally {
        createObjectURL.mockRestore();
        revokeObjectURL.mockRestore();
        clickAnchor.mockRestore();
      }
    });

    it("prevents duplicate memory export while pending and renders a section action error when the export rejects", async () => {
      const exportDeferred = createDeferred<never>();
      mockExportWorkspaceRunMemory.mockReturnValueOnce(exportDeferred.promise);

      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const inspectorPanel = getInspectorPanel();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Memory" }),
      );

      await screen.findByText("memory_api_key = memory api value");
      const exportButton = screen.getByRole("button", {
        name: "Export memory ledger",
      });
      fireEvent.click(exportButton);

      await waitFor(() => {
        expect(mockExportWorkspaceRunMemory).toHaveBeenCalledWith({
          runId: "run-created-1",
          format: "json",
        });
      });
      expect(mockExportWorkspaceRunMemory).toHaveBeenCalledTimes(1);

      await waitFor(() => {
        expect(exportButton).toBeDisabled();
        expect(exportButton).toHaveTextContent("Exporting…");
      });

      fireEvent.click(exportButton);
      expect(mockExportWorkspaceRunMemory).toHaveBeenCalledTimes(1);

      await act(async () => {
        exportDeferred.reject(new Error("Memory export unavailable"));
        await exportDeferred.promise.catch(() => undefined);
      });

      expect(
        await screen.findByText("Memory export unavailable"),
      ).toBeInTheDocument();
      expect(
        screen.getByText("memory_api_key = memory api value"),
      ).toBeInTheDocument();
      expect(mockExportWorkspaceRun).not.toHaveBeenCalled();
    });
  });

  describe("Inspector API-backed tabs", () => {
    it("disables console-specific trace, events, guardrails, and ops queries when the console is collapsed", async () => {
      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      fireEvent.click(
        within(screen.getByTestId("trace-console-bar")).getByRole("button", {
          name: "Open Raw events tab",
        }),
      );
      mockUseGetWorkspaceRunTraceSummary.mockClear();
      mockUseGetWorkspaceRunTrace.mockClear();
      mockUseGetWorkspaceRunEvents.mockClear();
      mockUseGetWorkspaceRunGuardrails.mockClear();
      mockUseGetWorkspaceRunOps.mockClear();

      fireEvent.click(
        within(screen.getByTestId("trace-console-bar")).getByRole("button", {
          name: "Collapse trace console",
        }),
      );

      await waitFor(() => {
        expect(mockUseGetWorkspaceRunTrace).toHaveBeenCalled();
        expect(mockUseGetWorkspaceRunEvents).toHaveBeenCalled();
        expect(mockUseGetWorkspaceRunGuardrails).toHaveBeenCalled();
        expect(mockUseGetWorkspaceRunOps).toHaveBeenCalled();
      });

      for (const hook of [
        mockUseGetWorkspaceRunTraceSummary,
        mockUseGetWorkspaceRunTrace,
        mockUseGetWorkspaceRunEvents,
        mockUseGetWorkspaceRunGuardrails,
        mockUseGetWorkspaceRunOps,
      ]) {
        expect(getWorkspaceQueryCalls(hook, { enabled: true })).toHaveLength(0);
      }
      expect(mockUseGetWorkspaceRunEvents).toHaveBeenCalledWith(
        { runId: "run-created-1", limit: 100 },
        { enabled: false, retry: false },
      );
    });

    it("switching active inspector tabs only enables the corresponding lazy query", async () => {
      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      fireEvent.click(
        within(screen.getByTestId("trace-console-bar")).getByRole("button", {
          name: "Collapse trace console",
        }),
      );

      const lazyHooks = [
        mockUseGetWorkspaceRunGuardrails,
        mockUseGetWorkspaceRunEvidence,
        mockUseGetWorkspaceRunTraceSummary,
        mockUseGetWorkspaceRunTrace,
        mockUseGetWorkspaceRunMemory,
        mockUseGetWorkspaceRunOps,
      ];
      const inspectorPanel = getInspectorPanel();
      const cases = [
        {
          label: "Guardrails",
          enabledHooks: [mockUseGetWorkspaceRunGuardrails],
        },
        { label: "Evidence", enabledHooks: [mockUseGetWorkspaceRunEvidence] },
        {
          label: "Trace",
          enabledHooks: [
            mockUseGetWorkspaceRunTraceSummary,
            mockUseGetWorkspaceRunTrace,
          ],
        },
        { label: "Memory", enabledHooks: [mockUseGetWorkspaceRunMemory] },
        { label: "Ops", enabledHooks: [mockUseGetWorkspaceRunOps] },
      ];

      for (const { label, enabledHooks } of cases) {
        for (const hook of lazyHooks) {
          hook.mockClear();
        }

        fireEvent.click(
          within(inspectorPanel).getByRole("tab", { name: label }),
        );

        await waitFor(() => {
          expect(
            within(inspectorPanel).getByRole("tab", { name: label }),
          ).toHaveAttribute("aria-selected", "true");
          for (const hook of enabledHooks) {
            expectWorkspaceQueryCall(hook, {
              runId: "run-created-1",
              enabled: true,
            });
          }
        });

        for (const hook of lazyHooks) {
          if (enabledHooks.includes(hook)) {
            continue;
          }
          expect(getWorkspaceQueryCalls(hook, { enabled: true })).toHaveLength(
            0,
          );
        }
      }
    });

    it("passes normalized query warning dots to each non-overview Inspector tab", async () => {
      const buildAlwaysAvailablePanelQueryResult = <T,>(
        data: T,
        refetch: jest.Mock,
      ) => ({
        data,
        isLoading: false,
        isFetching: false,
        error: null,
        refetch,
      });

      mockUseGetWorkspaceRunGuardrails.mockImplementation(() =>
        buildAlwaysAvailablePanelQueryResult(
          {
            summary: { passed: 1, total: 2, status: "warning" },
            checks: [
              {
                id: "guardrail-warning-api",
                name: "Guardrail warning from API",
                status: "warning",
                detail: "Guardrail API warning detail",
              },
            ],
            events: [],
          },
          mockRefetchWorkspaceRunGuardrails,
        ),
      );
      mockUseGetWorkspaceRunEvidence.mockImplementation(() =>
        buildAlwaysAvailablePanelQueryResult(
          {
            summary: {
              warehouse: "api warehouse",
              source: "api source",
              freshness: "stale",
              freshnessStatus: "stale",
              rowsScanned: "42",
              queryHash: "hash-api",
            },
            sources: [],
            evidenceSources: [
              {
                id: "evidence-low-confidence-api",
                name: "Evidence API source",
                nameRedacted: false,
                sourceType: "warehouse",
                confidence: 0.31,
                freshness: "stale",
                metadata: {
                  freshnessScore: 40,
                  freshnessStatus: "stale",
                  restricted: true,
                },
                createdAt: "2026-01-03T12:04:00Z",
              },
            ],
            confidence: 0.31,
            freshness: "stale",
          },
          mockRefetchWorkspaceRunEvidence,
        ),
      );
      mockUseGetWorkspaceRunTraceSummary.mockImplementation(() =>
        buildAlwaysAvailablePanelQueryResult(
          { timeline: [], handoff: [], replayAvailable: false },
          mockRefetchWorkspaceRunTraceSummary,
        ),
      );
      mockUseGetWorkspaceRunTrace.mockImplementation(() =>
        buildAlwaysAvailablePanelQueryResult(
          {
            lanes: [],
            segments: [],
            rawEvents: [
              {
                id: "trace-warning-api",
                timestamp: "12:04",
                title: "Trace API warning",
                message: "Trace API warning detail",
                level: "warning",
              },
            ],
            retryGroups: [],
          },
          mockRefetchWorkspaceRunTrace,
        ),
      );
      mockUseGetWorkspaceRunMemory.mockImplementation(() =>
        buildAlwaysAvailablePanelQueryResult(
          {
            items: [
              {
                id: "memory-rollback-api",
                scope: "session",
                operation: "set",
                key: "memory_api_key",
                value: "memory api value",
                redactedValue: null,
                reason: "Rollback available",
                expiry: "2026-02-01",
                rollbackAllowed: true,
                createdAt: "2026-01-03T12:04:00Z",
                traceEventId: null,
              },
            ],
          },
          mockRefetchWorkspaceRunMemory,
        ),
      );
      mockUseGetWorkspaceRunOps.mockImplementation(() =>
        buildAlwaysAvailablePanelQueryResult(
          {
            items: [],
            opsEvalMetrics: [
              {
                id: "ops-warning-api",
                name: "Ops warning metric",
                score: 0.51,
                threshold: 0.9,
                status: "warning",
              },
            ],
            opsSignals: [],
            latencySamples: [],
            regressionWatch: {
              openCount: 0,
              label: "Ops API regression watch",
              trendPoints: [],
            },
            computedAt: "2026-01-03T12:04:00Z",
          },
          mockRefetchWorkspaceRunOps,
        ),
      );

      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const inspectorPanel = getInspectorPanel();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Trace" }),
      );

      await waitFor(() => {
        expect(
          within(inspectorPanel).getByRole("tab", { name: "Trace" }),
        ).toHaveAttribute("aria-selected", "true");
        for (const dotTestId of [
          "inspector-tab-dot-guardrails",
          "inspector-tab-dot-evidence",
          "inspector-tab-dot-trace",
          "inspector-tab-dot-memory",
          "inspector-tab-dot-ops",
        ]) {
          expect(
            within(inspectorPanel).getByTestId(dotTestId),
          ).toBeInTheDocument();
        }
      });
      expect(
        within(inspectorPanel).queryByTestId("inspector-tab-dot-overview"),
      ).not.toBeInTheDocument();
    });

    it.each([
      {
        label: "Trace",
        activeTab: "trace",
        hooks: [
          mockUseGetWorkspaceRunTraceSummary,
          mockUseGetWorkspaceRunTrace,
        ],
      },
      {
        label: "Ops",
        activeTab: "ops",
        hooks: [mockUseGetWorkspaceRunOps],
      },
      {
        label: "Guardrails",
        activeTab: "guardrails",
        hooks: [mockUseGetWorkspaceRunGuardrails],
      },
      {
        label: "Evidence",
        activeTab: "evidence",
        hooks: [mockUseGetWorkspaceRunEvidence],
      },
    ] as const)(
      "enables $label fetching when the Inspector $label tab is selected while MainPanel stays conversational",
      async ({ label, hooks }) => {
        render(<AgentWorkspacePage />);

        const mainPanel = await bindDefaultSessionToWorkspaceRun();
        fireEvent.click(
          within(screen.getByTestId("trace-console-bar")).getByRole("button", {
            name: "Collapse trace console",
          }),
        );
        for (const hook of hooks) {
          hook.mockClear();
        }

        const inspectorPanel = getInspectorPanel();
        fireEvent.click(
          within(inspectorPanel).getByRole("tab", { name: label }),
        );

        await waitFor(() => {
          expect(
            within(inspectorPanel).getByRole("tab", { name: label }),
          ).toHaveAttribute("aria-selected", "true");
          expectMainConversationPrimary(mainPanel);
          for (const hook of hooks) {
            expectWorkspaceQueryCall(hook, {
              runId: "run-created-1",
              enabled: true,
            });
          }
        });
      },
    );

    it("renders no inspector tab dots for a local shell", async () => {
      render(<AgentWorkspacePage />);

      await findSessionButton("Default Session");

      expect(
        getInspectorPanel().querySelector(
          '[data-testid^="inspector-tab-dot-"]',
        ),
      ).toBeNull();
      expectNoEnabledRunScopedInspectorTabQueries();
    });

    it("keeps the Trace dot visible after switching away from Trace", async () => {
      mockUseGetWorkspaceRunTrace.mockImplementation(
        (params: { runId?: string }, options?: { enabled?: boolean }) =>
          buildPanelQueryResult(
            params,
            options,
            {
              lanes: [],
              segments: [],
              rawEvents: [
                {
                  id: "trace-warning-persisted-dot",
                  timestamp: "12:04",
                  title: "Trace warning",
                  message: "Trace warning detail",
                  level: "warning",
                },
              ],
              retryGroups: [],
            },
            mockRefetchWorkspaceRunTrace,
          ),
      );

      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const inspectorPanel = getInspectorPanel();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Trace" }),
      );

      await waitFor(() => {
        expect(
          within(inspectorPanel).getByTestId("inspector-tab-dot-trace"),
        ).toBeInTheDocument();
      });

      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
      );

      await waitFor(() => {
        expect(
          within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
        ).toHaveAttribute("aria-selected", "true");
        expect(
          within(inspectorPanel).getByTestId("inspector-tab-dot-trace"),
        ).toBeInTheDocument();
      });
    });

    it("keeps local shell diagnostic tabs on no-run copy without enabling run-scoped queries", async () => {
      mockGetSharedWorkspaceSessions.mockResolvedValue(
        buildSharedSessionsResponse([
          buildSharedSession("persisted-1", "Persisted shared session", {
            runId: "run-persisted-1",
            isLocalShell: false,
          }),
        ]),
      );

      render(<AgentWorkspacePage />);

      const persistedSession = await findSessionButton(
        "Persisted shared session",
      );
      fireEvent.click(persistedSession);
      await screen.findByTestId("workspace-run-detail");

      const defaultSession = getSessionButton("Default Session");
      fireEvent.click(defaultSession);
      await waitFor(() => {
        expect(defaultSession).not.toHaveAttribute("data-run-id");
      });

      const inspectorPanel = getInspectorPanel();
      const cases = [
        {
          label: "Trace",
          expectedCopy: "Run data will appear after first execution.",
        },
        {
          label: "Guardrails",
          expectedCopy: "Run data will appear after first execution.",
        },
        {
          label: "Evidence",
          expectedCopy: "Run data will appear after first execution.",
        },
        {
          label: "Memory",
          expectedCopy: "Run data will appear after first execution.",
        },
        {
          label: "Ops",
          expectedCopy: "Ops telemetry is unavailable in a local shell.",
        },
      ];

      for (const hook of [
        mockUseGetWorkspaceRunDetail,
        mockUseGetWorkspaceRunTopBar,
        mockUseGetWorkspaceRunMessages,
        mockUseGetWorkspaceRunGuardrails,
        mockUseGetWorkspaceRunEvidence,
        mockUseGetWorkspaceRunEvents,
        mockUseGetWorkspaceRunTraceSummary,
        mockUseGetWorkspaceRunTrace,
        mockUseGetWorkspaceRunMemory,
        mockUseGetWorkspaceRunOps,
      ]) {
        hook.mockClear();
      }
      MockEventSource.constructedUrls = [];

      for (const { label, expectedCopy } of cases) {
        fireEvent.click(
          within(inspectorPanel).getByRole("tab", { name: label }),
        );

        await waitFor(() => {
          expect(
            within(inspectorPanel).getByRole("tab", { name: label }),
          ).toHaveAttribute("aria-selected", "true");
          expect(
            within(inspectorPanel).getByText(expectedCopy, { exact: false }),
          ).toBeInTheDocument();
        });

        expectNoEnabledRunScopedWorkspaceQueries();
        expect(MockEventSource.constructedUrls).toHaveLength(0);
      }
    });

    it("disables Evidence fetching for a local shell before a run is persisted", async () => {
      render(<AgentWorkspacePage />);

      await findSessionButton("Default Session");
      mockUseGetWorkspaceRunEvidence.mockClear();

      const inspectorPanel = getInspectorPanel();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
      );

      await waitFor(() => {
        expect(
          within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
        ).toHaveAttribute("aria-selected", "true");
        expect(
          within(inspectorPanel).getByText(
            "Run data will appear after first execution.",
          ),
        ).toBeInTheDocument();
      });

      expect(
        (
          mockUseGetWorkspaceRunEvidence.mock.calls as WorkspaceQueryCall[]
        ).some(
          ([params, options]) => !params.runId && options?.enabled === false,
        ),
      ).toBe(true);
      expect(
        getWorkspaceQueryCalls(mockUseGetWorkspaceRunEvidence, {
          enabled: true,
        }),
      ).toHaveLength(0);
    });

    it("disables Memory fetching for a local shell before a run is persisted", async () => {
      render(<AgentWorkspacePage />);

      await findSessionButton("Default Session");
      mockUseGetWorkspaceRunMemory.mockClear();

      const inspectorPanel = getInspectorPanel();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Memory" }),
      );

      await waitFor(() => {
        expect(
          within(inspectorPanel).getByRole("tab", { name: "Memory" }),
        ).toHaveAttribute("aria-selected", "true");
      });

      expect(
        (mockUseGetWorkspaceRunMemory.mock.calls as WorkspaceQueryCall[]).some(
          ([params, options]) => !params.runId && options?.enabled === false,
        ),
      ).toBe(true);
      expect(
        getWorkspaceQueryCalls(mockUseGetWorkspaceRunMemory, { enabled: true }),
      ).toHaveLength(0);
    });

    it("disables Evidence fetching when a selected shared session is missing a runId", async () => {
      mockGetSharedWorkspaceSessions.mockResolvedValue({
        data: {
          items: [
            buildSharedSession("missing-run", "Missing run session", {
              runId: undefined,
              isLocalShell: false,
            }),
          ],
          nextCursor: null,
        },
      });

      render(<AgentWorkspacePage />);

      const missingRunSession = await findSessionButton("Missing run session");
      fireEvent.click(missingRunSession);
      mockUseGetWorkspaceRunEvidence.mockClear();

      const inspectorPanel = getInspectorPanel();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
      );

      await waitFor(() => {
        expect(
          within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
        ).toHaveAttribute("aria-selected", "true");
        expect(
          within(inspectorPanel).getByText(
            "Run data will appear after first execution.",
          ),
        ).toBeInTheDocument();
      });

      expect(
        (
          mockUseGetWorkspaceRunEvidence.mock.calls as WorkspaceQueryCall[]
        ).some(
          ([params, options]) => !params.runId && options?.enabled === false,
        ),
      ).toBe(true);
      expect(
        getWorkspaceQueryCalls(mockUseGetWorkspaceRunEvidence, {
          enabled: true,
        }),
      ).toHaveLength(0);
    });

    it.each([
      {
        tab: "guardrails",
        panelTestId: "main-guardrails-panel",
        label: "Guardrails",
        hook: mockUseGetWorkspaceRunGuardrails,
      },
      {
        tab: "evidence",
        panelTestId: "main-evidence-panel",
        label: "Evidence",
        hook: mockUseGetWorkspaceRunEvidence,
      },
      {
        tab: "trace",
        panelTestId: "main-trace-panel",
        label: "Trace",
        hook: mockUseGetWorkspaceRunTrace,
      },
      {
        tab: "memory",
        panelTestId: "main-memory-panel",
        label: "Memory",
        hook: mockUseGetWorkspaceRunMemory,
      },
      {
        tab: "ops",
        panelTestId: "main-ops-panel",
        label: "Ops",
        hook: mockUseGetWorkspaceRunOps,
      },
    ])(
      "keeps the $label workspace tab in Inspector and out of MainPanel",
      async ({ tab, panelTestId, label, hook }) => {
        render(<AgentWorkspacePage />);

        const mainPanel = await bindDefaultSessionToWorkspaceRun();
        const inspectorPanel = getInspectorPanel();
        expect(screen.queryByTestId(panelTestId)).not.toBeInTheDocument();

        fireEvent.click(
          within(inspectorPanel).getByRole("tab", { name: label }),
        );

        await waitFor(() => {
          expect(
            within(inspectorPanel).getByRole("tab", { name: label }),
          ).toHaveAttribute("aria-selected", "true");
          expect(screen.queryByTestId(panelTestId)).not.toBeInTheDocument();
          expectMainConversationPrimary(mainPanel);
        });
        const expectedParams = { runId: "run-created-1" };
        expect(hook).toHaveBeenCalledWith(
          expect.objectContaining(expectedParams),
          expect.objectContaining({ enabled: true, retry: false }),
        );
      },
    );

    it("uses the same activeTab when the Inspector tab changes without replacing the MainPanel conversation", async () => {
      mockUseGetWorkspaceRunEvidence.mockImplementation(
        (
          params: { runId?: string; activeTab?: string },
          options?: { enabled?: boolean },
        ) =>
          buildPanelQueryResult(
            params,
            options,
            {
              summary: {
                warehouse: "inspector warehouse",
                source: "inspector source",
                freshness: "fresh",
                rowsScanned: "9",
                queryHash: "inspector-hash",
              },
              sources: [],
              evidenceSources: [
                {
                  id: "evidence-inspector-source",
                  name: "Inspector Evidence API source",
                  nameRedacted: false,
                  sourceType: "warehouse",
                  confidence: 0.92,
                  freshness: "1m",
                  metadata: {},
                  createdAt: "2026-01-03T12:04:00Z",
                },
              ],
              confidence: 0.92,
              freshness: "1m",
            },
            mockRefetchWorkspaceRunEvidence,
          ),
      );
      mockUseGetWorkspaceRunGuardrails.mockImplementation(
        (params: { runId?: string }, options?: { enabled?: boolean }) => ({
          data: undefined,
          isLoading: false,
          error: isWorkspaceQueryEnabled(params, options)
            ? new Error("Inactive guardrails error must not render on evidence")
            : null,
          refetch: mockRefetchWorkspaceRunGuardrails,
        }),
      );

      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const mainPanel = await screen.findByTestId("workspace-run-detail");
      const inspectorPanel = getInspectorPanel();

      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
      );

      await waitFor(() => {
        expect(
          within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
        ).toHaveAttribute("aria-selected", "true");
      });
      expectMainConversationPrimary(mainPanel);
      expect(
        within(mainPanel).queryByText("Inspector Evidence API source"),
      ).not.toBeInTheDocument();
      expect(
        within(mainPanel).queryByText(
          "Inactive guardrails error must not render on evidence",
        ),
      ).not.toBeInTheDocument();
      expect(mockUseGetWorkspaceRunEvidence).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-created-1",
        }),
        expect.objectContaining({ enabled: true, retry: false }),
      );
    });

    it("redacts API evidence source names in the rendered Evidence tab", async () => {
      mockUseGetWorkspaceRunEvidence.mockImplementation(
        (
          params: { runId?: string; activeTab?: string },
          options?: { enabled?: boolean },
        ) =>
          buildPanelQueryResult(
            params,
            options,
            {
              summary: {
                warehouse: "inspector warehouse",
                source: "inspector source",
                freshness: "fresh",
                rowsScanned: "9",
                queryHash: "inspector-hash",
              },
              sources: [],
              evidenceSources: [
                {
                  id: "evidence-inspector-source",
                  name: "Sensitive Original Name",
                  nameRedacted: true,
                  sourceType: "warehouse",
                  confidence: 0.92,
                  freshness: "1m",
                  metadata: {},
                  createdAt: "2026-01-03T12:04:00Z",
                },
              ],
              confidence: 0.92,
              freshness: "1m",
            },
            mockRefetchWorkspaceRunEvidence,
          ),
      );

      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const inspectorPanel = getInspectorPanel();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
      );

      await waitFor(() => {
        expect(
          within(inspectorPanel).getByRole("tab", { name: "Evidence" }),
        ).toHaveAttribute("aria-selected", "true");
      });

      expect(
        within(inspectorPanel).getAllByText("Redacted source").length,
      ).toBeGreaterThan(0);
      expect(
        within(inspectorPanel).queryByText("Sensitive Original Name"),
      ).not.toBeInTheDocument();
    });

    it("sends the newly selected run ID to workspace queries from Inspector tabs", async () => {
      mockGetSharedWorkspaceSessions.mockResolvedValue(
        buildSharedSessionsResponse([
          buildSharedSession("persisted-a", "Persisted run A", {
            runId: "run-persisted-a",
            isDefault: true,
          }),
          buildSharedSession("persisted-b", "Persisted run B", {
            runId: "run-persisted-b",
            isDefault: false,
          }),
        ]),
      );

      render(<AgentWorkspacePage />);

      await findSessionButton("Persisted run A");
      fireEvent.click(await findSessionButton("Persisted run B"));
      await waitFor(() => {
        expect(getSessionButton("Persisted run B")).toHaveAttribute(
          "aria-current",
          "true",
        );
      });

      const mainPanel = screen.getByTestId("workspace-run-detail");
      const inspectorPanel = getInspectorPanel();
      fireEvent.click(
        within(inspectorPanel).getByRole("tab", { name: "Memory" }),
      );

      await waitFor(() => {
        expect(mockUseGetWorkspaceRunMemory).toHaveBeenCalledWith(
          expect.objectContaining({
            runId: "run-persisted-b",
          }),
          expect.objectContaining({ enabled: true, retry: false }),
        );
        expect(
          within(inspectorPanel).getByRole("tab", { name: "Memory" }),
        ).toHaveAttribute("aria-selected", "true");
      });
      expectMainConversationPrimary(mainPanel);
      expect(
        within(mainPanel).queryByText("memory_api_key"),
      ).not.toBeInTheDocument();
    });
  });

  const expectPayloadToExcludeUnsupportedSchemaFields = (
    payload: Record<string, unknown>,
  ) => {
    const serializedPayload = JSON.stringify(payload);

    for (const unsupportedField of [
      "selectedAgent",
      "evidenceScope",
      "memoryScope",
      "tenant",
      "tenantId",
      "owner",
      "ownerId",
      "flowId",
      "flowData",
      "flowMutation",
      "nodes",
      "edges",
    ]) {
      expect(serializedPayload).not.toContain(unsupportedField);
    }
  };

  it("branches the selected run, refetches sessions, and selects the child run through visible UI", async () => {
    mockBranchWorkspaceRun.mockResolvedValueOnce({
      id: "run-child-1",
      flowId: "flow-1",
      sessionId: "child-session",
      title: "Branch of Default Session",
      status: "PENDING",
      tenantId: "tenant-1",
      environment: "STAGING · us-west-2",
      scope: "workspace_ro",
      parentRunId: "run-created-1",
      createdAt: "2026-01-03T12:10:00Z",
      updatedAt: "2026-01-03T12:10:00Z",
      display: { statusText: "PENDING" },
      runDisplayId: "run · child",
      agentName: "branch_agent",
      agentPath: "branch_agent → responder",
      tenant: "tenant: finance",
      initiatedBy: "api-user@example.com",
    });
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("child-session", "Branch of Default Session", {
          runId: "run-child-1",
          status: "PENDING",
        }),
        buildSharedSession("default-session", "Default Session", {
          runId: "run-created-1",
          isDefault: true,
        }),
      ]),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    mockGetSharedWorkspaceSessions.mockClear();
    fireEvent.click(
      screen.getByRole("button", { name: "Branch workspace run" }),
    );

    await waitFor(() => {
      expect(mockBranchWorkspaceRun).toHaveBeenCalledWith({
        runId: "run-created-1",
        title: "Branch of Default Session",
        copyEvidenceScope: true,
        copyMemoryScope: true,
        copyToolChoices: true,
      });
    });
    expectPayloadToExcludeUnsupportedSchemaFields(
      mockBranchWorkspaceRun.mock.calls[0][0],
    );
    const childSession = await findSessionButton("Branch of Default Session");
    expect(childSession).toHaveAttribute("data-run-id", "run-child-1");
    fireEvent.click(screen.getByRole("tab", { name: "Pending" }));
    expect(
      await findSessionButton("Branch of Default Session"),
    ).toHaveAttribute("data-run-id", "run-child-1");
    expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunMessages).toHaveBeenCalled();
    await waitFor(() => {
      expect(mockUseGetWorkspaceRunDetail).toHaveBeenCalledWith(
        { runId: "run-child-1" },
        { enabled: true, retry: false },
      );
    });
  });

  it("keeps the original run selected and alerts when branching fails", async () => {
    mockBranchWorkspaceRun.mockRejectedValueOnce(new Error("Branch failed"));

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(
      screen.getByRole("button", { name: "Branch workspace run" }),
    );

    await waitFor(() => {
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Unable to branch run",
        list: ["Branch failed"],
      });
    });
    expect(getSessionButton("Default Session")).toHaveAttribute(
      "data-run-id",
      "run-created-1",
    );
    expect(
      screen.getByRole("heading", { name: "API workspace run detail" }),
    ).toBeInTheDocument();
    expectPayloadToExcludeUnsupportedSchemaFields(
      mockBranchWorkspaceRun.mock.calls[0][0],
    );
  });

  it.each([
    [
      "approval.pendingCount",
      {
        approval: { pendingCount: 4 },
        approvalRequests: [{ status: "pending" }],
        display: { approvalsText: "2 approvals pending" },
      },
      "Open approvals, 4 approvals pending",
      "4 approvals pending",
    ],
    [
      "approval request statuses",
      {
        approval: {},
        approvalRequests: [
          { status: "pending" },
          { state: "PENDING" },
          { decision: "blocked" },
          { status: "awaiting_review" },
          { status: "approved" },
        ],
      },
      "Open approvals, 4 approvals pending",
      "4 approvals pending",
    ],
    [
      "display approvals text",
      {
        approval: {},
        display: { approvalsText: "2 approvals pending" },
      },
      "Open approvals, 2 approvals pending",
      "2 approvals pending",
    ],
    [
      "shell fallback",
      { approval: {} },
      "Open approvals, 0 approvals pending",
      "No approvals pending",
    ],
  ] as const)(
    "maps approval pending count from %s",
    async (_source, detailOverrides, accessibleName, visibleText) => {
      mockUseGetWorkspaceRunDetail.mockImplementation(
        (params: { runId?: string }, options?: { enabled?: boolean }) => ({
          data:
            params.runId === "run-created-1" && options?.enabled !== false
              ? buildWorkspaceRunDetail(detailOverrides)
              : undefined,
          isLoading: false,
          refetch: mockRefetchWorkspaceRunDetail,
        }),
      );

      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      const approvalsButton = screen.getByRole("button", {
        name: accessibleName,
      });
      expect(approvalsButton).toHaveTextContent(visibleText);
      if (visibleText === "No approvals pending") {
        expect(approvalsButton).toBeDisabled();
      } else {
        expect(approvalsButton).not.toBeDisabled();
      }
    },
  );

  it("routes top bar approvals to the Inspector Overview tab where approval actions are visible", async () => {
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-created-1" && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                status: "BLOCKED",
                display: { statusText: "BLOCKED" },
                approval: {
                  id: "approval-pending-1",
                  pendingCount: 1,
                  title: "Review blocked action",
                  description: "Confirm before the agent continues",
                  recommendedAction: "approve",
                },
                uncertainty: {
                  reasons: ["Approval required before continuation"],
                },
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();
    const inspectorPanel = getInspectorPanel();
    selectInspectorTab("Guardrails");

    fireEvent.click(
      screen.getByRole("button", {
        name: "Open approvals, 1 approval pending",
      }),
    );

    await waitFor(() => {
      expectInspectorTabSelected(inspectorPanel, "Overview");
    });
    expect(
      within(inspectorPanel).getByText("Review blocked action"),
    ).toBeVisible();
    expect(
      within(inspectorPanel).getByRole("button", { name: "Approve" }),
    ).toBeVisible();
    expect(
      within(inspectorPanel).getByRole("button", { name: "Deny" }),
    ).toBeVisible();
    expect(
      within(inspectorPanel).getByRole("button", { name: "Review" }),
    ).toBeVisible();
    expectMainConversationPrimary(mainPanel);
    expect(
      within(mainPanel).queryByText("Review blocked action"),
    ).not.toBeInTheDocument();
  });

  it("clicking Refresh refetches TopBar summary and selected run messages", async () => {
    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    mockRefetchWorkspaceRunDetail.mockClear();
    mockRefetchWorkspaceRunTopBar.mockClear();
    mockRefetchWorkspaceRunMessages.mockClear();
    mockRefetchWorkspaceRunTraceSummary.mockClear();
    mockRefetchWorkspaceRunTrace.mockClear();
    mockRefetchWorkspaceRunGuardrails.mockClear();
    mockRefetchWorkspaceRunEvidence.mockClear();
    mockRefetchWorkspaceRunMemory.mockClear();
    mockRefetchWorkspaceRunOps.mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Refresh run" }));

    expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalledTimes(1);
    expect(mockRefetchWorkspaceRunDetail).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunMessages).toHaveBeenCalledTimes(1);
    expect(mockRefetchWorkspaceRunTraceSummary).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTrace).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunGuardrails).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunEvidence).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunMemory).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunOps).not.toHaveBeenCalled();
  });

  it.each([
    {
      activeTab: "trace",
      label: "Trace",
      content: "Trace API lane",
      expectedRefetches: [
        mockRefetchWorkspaceRunTraceSummary,
        mockRefetchWorkspaceRunTrace,
      ],
      unexpectedRefetches: [
        mockRefetchWorkspaceRunGuardrails,
        mockRefetchWorkspaceRunEvidence,
        mockRefetchWorkspaceRunMemory,
        mockRefetchWorkspaceRunOps,
      ],
    },
    {
      activeTab: "guardrails",
      label: "Guardrails",
      content: "Guardrails API check",
      expectedRefetches: [mockRefetchWorkspaceRunGuardrails],
      unexpectedRefetches: [
        mockRefetchWorkspaceRunTraceSummary,
        mockRefetchWorkspaceRunTrace,
        mockRefetchWorkspaceRunEvidence,
        mockRefetchWorkspaceRunMemory,
        mockRefetchWorkspaceRunOps,
      ],
    },
    {
      activeTab: "evidence",
      label: "Evidence",
      content: "Evidence API source",
      expectedRefetches: [mockRefetchWorkspaceRunEvidence],
      unexpectedRefetches: [
        mockRefetchWorkspaceRunTraceSummary,
        mockRefetchWorkspaceRunTrace,
        mockRefetchWorkspaceRunGuardrails,
        mockRefetchWorkspaceRunMemory,
        mockRefetchWorkspaceRunOps,
      ],
    },
    {
      activeTab: "memory",
      label: "Memory",
      content: "memory api value",
      expectedRefetches: [mockRefetchWorkspaceRunMemory],
      unexpectedRefetches: [
        mockRefetchWorkspaceRunTraceSummary,
        mockRefetchWorkspaceRunTrace,
        mockRefetchWorkspaceRunGuardrails,
        mockRefetchWorkspaceRunEvidence,
        mockRefetchWorkspaceRunOps,
      ],
    },
    {
      activeTab: "ops",
      label: "Ops",
      content: "Ops API eval",
      expectedRefetches: [mockRefetchWorkspaceRunOps],
      unexpectedRefetches: [
        mockRefetchWorkspaceRunTraceSummary,
        mockRefetchWorkspaceRunTrace,
        mockRefetchWorkspaceRunGuardrails,
        mockRefetchWorkspaceRunEvidence,
        mockRefetchWorkspaceRunMemory,
      ],
    },
  ] as const)(
    "clicking Refresh on $activeTab refetches TopBar summary, messages, and only active panel data",
    async ({ label, expectedRefetches, unexpectedRefetches }) => {
      render(<AgentWorkspacePage />);

      const mainPanel = await bindDefaultSessionToWorkspaceRun();
      const inspectorPanel = getInspectorPanel();
      fireEvent.click(within(inspectorPanel).getByRole("tab", { name: label }));
      await waitFor(() => {
        expect(
          within(inspectorPanel).getByRole("tab", { name: label }),
        ).toHaveAttribute("aria-selected", "true");
      });
      expectMainConversationPrimary(mainPanel);

      mockRefetchWorkspaceRunDetail.mockClear();
      mockRefetchWorkspaceRunTopBar.mockClear();
      mockRefetchWorkspaceRunMessages.mockClear();
      for (const refetchMock of [
        mockRefetchWorkspaceRunTraceSummary,
        mockRefetchWorkspaceRunTrace,
        mockRefetchWorkspaceRunGuardrails,
        mockRefetchWorkspaceRunEvidence,
        mockRefetchWorkspaceRunMemory,
        mockRefetchWorkspaceRunOps,
      ]) {
        refetchMock.mockClear();
      }

      fireEvent.click(screen.getByRole("button", { name: "Refresh run" }));

      expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalledTimes(1);
      expect(mockRefetchWorkspaceRunDetail).not.toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunMessages).toHaveBeenCalledTimes(1);
      for (const refetchMock of expectedRefetches) {
        expect(refetchMock).toHaveBeenCalledTimes(1);
      }
      for (const refetchMock of unexpectedRefetches) {
        expect(refetchMock).not.toHaveBeenCalled();
      }
    },
  );

  it("clicking Scope Lock patches the selected run with the toggled value", async () => {
    mockPatchWorkspaceRun.mockReset();
    mockPatchWorkspaceRun.mockResolvedValue(
      buildWorkspaceRunDetail({
        display: { scopeLocked: true },
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Toggle scope lock" }));

    await waitFor(() => {
      expect(mockPatchWorkspaceRun).toHaveBeenCalledWith({
        runId: "run-created-1",
        title: "API workspace run detail",
        pinned: false,
        scopeLocked: true,
      });
    });
    expectPayloadToExcludeUnsupportedSchemaFields(
      mockPatchWorkspaceRun.mock.calls[0][0],
    );
  });

  it("rolls back the top bar Scope Lock UI when PATCH fails", async () => {
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-created-1" && options?.enabled !== false
            ? buildWorkspaceRunDetail({ display: { scopeLocked: false } })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );
    mockPatchWorkspaceRun.mockReset();
    mockPatchWorkspaceRun.mockRejectedValueOnce(new Error("Patch failed"));

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Toggle scope lock" }));

    await waitFor(() => {
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Scope lock update failed",
        list: ["Patch failed"],
      });
    });

    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
    expect(
      screen.getByRole("button", { name: "Lock scope" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Unlock scope" }),
    ).not.toBeInTheDocument();
  });

  it("disables Scope Lock for a local shell before a run is persisted and does not patch", async () => {
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");

    const scopeLockButton = screen.getByRole("button", {
      name: "Toggle scope lock",
    });

    expect(scopeLockButton).toBeDisabled();
    fireEvent.click(scopeLockButton);
    expect(mockPatchWorkspaceRun).not.toHaveBeenCalled();
  });

  it("disables Scope Lock while the run PATCH mutation is pending", async () => {
    const { rerender } = render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    mockIsUpdatingRun = true;
    rerender(<AgentWorkspacePage />);

    const scopeLockButton = screen.getByRole("button", {
      name: "Updating scope lock…",
    });

    expect(scopeLockButton).toBeDisabled();
    expect(scopeLockButton).toHaveAttribute("aria-busy", "true");
    fireEvent.click(scopeLockButton);
    expect(mockPatchWorkspaceRun).not.toHaveBeenCalled();
  });

  it("keeps notification aria-label counts synchronized with the badge", async () => {
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-created-1" && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                display: { notificationAttentionCount: 7 },
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    const notificationsButton = screen.getByRole("button", {
      name: "Open notifications, 7 attention items",
    });

    expect(within(notificationsButton).getByText("7")).toBeInTheDocument();
  });

  it("routes top bar notifications to the Inspector trace tab for the selected run", async () => {
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-created-1" && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                display: { notificationAttentionCount: 3 },
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    const mainPanel = await bindDefaultSessionToWorkspaceRun();
    const inspectorPanel = getInspectorPanel();
    expect(screen.queryByTestId("main-trace-panel")).not.toBeInTheDocument();

    fireEvent.click(
      screen.getByRole("button", {
        name: "Open notifications, 3 attention items",
      }),
    );

    await waitFor(() => {
      expect(
        within(inspectorPanel).getByRole("tab", { name: "Trace" }),
      ).toHaveAttribute("aria-selected", "true");
      expect(mockUseGetWorkspaceRunTrace).toHaveBeenCalledWith(
        expect.objectContaining({ runId: "run-created-1" }),
        expect.objectContaining({ enabled: true, retry: false }),
      );
    });
    expect(screen.queryByTestId("main-trace-panel")).not.toBeInTheDocument();
    expectMainConversationPrimary(mainPanel);
  });

  it("opens export menu and exports the selected run as JSON with safe feedback", async () => {
    if (!("createObjectURL" in URL)) {
      Object.defineProperty(URL, "createObjectURL", {
        configurable: true,
        value: jest.fn(),
      });
    }
    if (!("revokeObjectURL" in URL)) {
      Object.defineProperty(URL, "revokeObjectURL", {
        configurable: true,
        value: jest.fn(),
      });
    }
    const createObjectURL = jest
      .spyOn(URL, "createObjectURL")
      .mockReturnValue("blob:workspace-run-export");
    const revokeObjectURL = jest
      .spyOn(URL, "revokeObjectURL")
      .mockImplementation(() => undefined);
    const clickAnchor = jest
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        capturedAnchorDownloads.push(this.download);
      });
    mockExportWorkspaceRun.mockResolvedValueOnce({
      data: JSON.stringify({
        id: "run-created-1",
        audit: { eventType: "run.exported" },
      }),
      headers: {
        "content-disposition": 'attachment; filename="workspace-run.json"',
      },
    });

    try {
      render(<AgentWorkspacePage />);

      await bindDefaultSessionToWorkspaceRun();
      mockGetSharedWorkspaceSessions.mockClear();
      fireEvent.click(screen.getByTestId("workspace-export-button"));
      expect(screen.getByTestId("workspace-export-json")).toBeInTheDocument();
      expect(
        screen.getByTestId("workspace-export-markdown"),
      ).toBeInTheDocument();
      fireEvent.click(screen.getByTestId("workspace-export-json"));

      await waitFor(() => {
        expect(mockExportWorkspaceRun).toHaveBeenCalledWith({
          runId: "run-created-1",
          format: "json",
        });
      });
      expectPayloadToExcludeUnsupportedSchemaFields(
        mockExportWorkspaceRun.mock.calls[0][0],
      );
      await waitFor(() =>
        expect(screen.getByTestId("workspace-export-status")).toHaveTextContent(
          "Export completed",
        ),
      );
      expect(screen.getByTestId("workspace-export-status")).toHaveTextContent(
        "restricted preview markers not shown",
      );
      expect(mockSetSuccessData).toHaveBeenCalledWith({
        title: "Export completed",
      });
      expect(createObjectURL).toHaveBeenCalledWith(expect.any(Blob));
      expect(clickAnchor).toHaveBeenCalled();
      expect(revokeObjectURL).toHaveBeenCalledWith("blob:workspace-run-export");
      expect(mockGetSharedWorkspaceSessions).not.toHaveBeenCalled();
      expect(mockBranchWorkspaceRun).not.toHaveBeenCalled();
      expect(mockPatchWorkspaceRun).not.toHaveBeenCalled();
      expect(getSessionButton("Default Session")).toHaveAttribute(
        "data-run-id",
        "run-created-1",
      );
      expect(
        screen.getByRole("heading", { name: "API workspace run detail" }),
      ).toBeInTheDocument();
    } finally {
      createObjectURL.mockRestore();
      revokeObjectURL.mockRestore();
      clickAnchor.mockRestore();
    }
  });

  it("exports the selected run as Markdown from the export menu", async () => {
    if (!("createObjectURL" in URL)) {
      Object.defineProperty(URL, "createObjectURL", {
        configurable: true,
        value: jest.fn(),
      });
    }
    if (!("revokeObjectURL" in URL)) {
      Object.defineProperty(URL, "revokeObjectURL", {
        configurable: true,
        value: jest.fn(),
      });
    }
    const createObjectURL = jest
      .spyOn(URL, "createObjectURL")
      .mockReturnValue("blob:workspace-run-export-md");
    const revokeObjectURL = jest
      .spyOn(URL, "revokeObjectURL")
      .mockImplementation(() => undefined);
    const clickAnchor = jest
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(function (this: HTMLAnchorElement) {
        capturedAnchorDownloads.push(this.download);
      });
    mockExportWorkspaceRun.mockResolvedValueOnce({
      data: "# Workspace Run\n\n## Audit\n",
      headers: {
        "content-disposition": 'attachment; filename="workspace-run.md"',
      },
    });

    try {
      render(<AgentWorkspacePage />);
      await bindDefaultSessionToWorkspaceRun();

      fireEvent.click(screen.getByTestId("workspace-export-button"));
      fireEvent.click(screen.getByTestId("workspace-export-markdown"));

      await waitFor(() => {
        expect(mockExportWorkspaceRun).toHaveBeenCalledWith({
          runId: "run-created-1",
          format: "markdown",
        });
      });
      await waitFor(() =>
        expect(screen.getByTestId("workspace-export-status")).toHaveTextContent(
          "Export completed",
        ),
      );
      expect(createObjectURL).toHaveBeenCalledWith(expect.any(Blob));
      expect(clickAnchor).toHaveBeenCalled();
      expect(revokeObjectURL).toHaveBeenCalledWith(
        "blob:workspace-run-export-md",
      );
    } finally {
      createObjectURL.mockRestore();
      revokeObjectURL.mockRestore();
      clickAnchor.mockRestore();
    }
  });

  it("shows a safe export failure without leaking sensitive error details", async () => {
    mockExportWorkspaceRun.mockRejectedValueOnce(
      new Error("password token raw tool output failed"),
    );

    render(<AgentWorkspacePage />);
    await bindDefaultSessionToWorkspaceRun();

    fireEvent.click(screen.getByTestId("workspace-export-button"));
    fireEvent.click(screen.getByTestId("workspace-export-json"));

    await waitFor(() =>
      expect(screen.getByTestId("workspace-export-status")).toHaveTextContent(
        "Export failed: The export request failed. Sensitive error details were hidden.",
      ),
    );
    expect(mockSetErrorData).toHaveBeenCalledWith({
      title: "Export failed",
      list: ["The export request failed. Sensitive error details were hidden."],
    });
    expect(
      screen.queryByText(/password token raw tool output/i),
    ).not.toBeInTheDocument();
  });

  it("does not render export controls or call export for a local shell", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce({
      items: [],
      nextCursor: null,
    });

    render(<AgentWorkspacePage />);

    await waitFor(() =>
      expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument(),
    );
    expect(
      screen.queryByTestId("workspace-export-button"),
    ).not.toBeInTheDocument();
    expect(mockExportWorkspaceRun).not.toHaveBeenCalled();
  });

  it("keeps the export preview summary free of sensitive payload content", async () => {
    if (!("createObjectURL" in URL)) {
      Object.defineProperty(URL, "createObjectURL", {
        configurable: true,
        value: jest.fn(),
      });
    }
    if (!("revokeObjectURL" in URL)) {
      Object.defineProperty(URL, "revokeObjectURL", {
        configurable: true,
        value: jest.fn(),
      });
    }
    const createObjectURL = jest
      .spyOn(URL, "createObjectURL")
      .mockReturnValue("blob:workspace-run-export-sensitive");
    const revokeObjectURL = jest
      .spyOn(URL, "revokeObjectURL")
      .mockImplementation(() => undefined);
    const clickAnchor = jest
      .spyOn(HTMLAnchorElement.prototype, "click")
      .mockImplementation(() => undefined);
    mockExportWorkspaceRun.mockResolvedValueOnce({
      data: JSON.stringify({
        run: { id: "run-created-1" },
        secret: "do-not-render",
        token: "do-not-render",
        rawToolInput: "do-not-render",
      }),
      headers: {},
    });

    try {
      render(<AgentWorkspacePage />);
      await bindDefaultSessionToWorkspaceRun();

      fireEvent.click(screen.getByTestId("workspace-export-button"));
      fireEvent.click(screen.getByTestId("workspace-export-json"));

      await waitFor(() =>
        expect(screen.getByTestId("workspace-export-status")).toHaveTextContent(
          "restricted preview content hidden",
        ),
      );
      expect(screen.queryByText(/do-not-render/i)).not.toBeInTheDocument();
      expect(
        screen.queryByText(/secret|token|rawToolInput/i),
      ).not.toBeInTheDocument();
    } finally {
      createObjectURL.mockRestore();
      revokeObjectURL.mockRestore();
      clickAnchor.mockRestore();
    }
  });

  it("opening run menu focuses and selects the full title input", async () => {
    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));

    const titleInput = screen.getByTestId(
      "workspace-run-menu-title-input",
    ) as HTMLInputElement;
    expect(titleInput).toHaveAttribute("id", "workspace-run-menu-title-input");
    expect(titleInput).toHaveValue("API workspace run detail");
    await waitFor(() => {
      expect(titleInput).toHaveFocus();
      expect(titleInput.selectionStart).toBe(0);
      expect(titleInput.selectionEnd).toBe("API workspace run detail".length);
    });
  });

  it("typing title and pressing Enter saves", async () => {
    mockPatchWorkspaceRun.mockReset();
    mockPatchWorkspaceRun.mockResolvedValue(
      buildWorkspaceRunDetail({
        id: "run-created-1",
        title: "Keyboard saved run",
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
    const titleInput = screen.getByTestId("workspace-run-menu-title-input");

    fireEvent.change(titleInput, {
      target: { value: "Keyboard saved run" },
    });
    fireEvent.keyDown(titleInput, { key: "Enter", code: "Enter" });

    await waitFor(() => {
      expect(mockPatchWorkspaceRun).toHaveBeenCalledWith({
        runId: "run-created-1",
        title: "Keyboard saved run",
        pinned: false,
        scopeLocked: false,
      });
    });
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  });

  it("pressing Escape closes without saving", async () => {
    mockPatchWorkspaceRun.mockReset();

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
    const titleInput = screen.getByTestId("workspace-run-menu-title-input");

    fireEvent.change(titleInput, {
      target: { value: "Discarded title" },
    });
    fireEvent.keyDown(titleInput, { key: "Escape", code: "Escape" });

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(mockPatchWorkspaceRun).not.toHaveBeenCalled();
    expect(
      screen.getByRole("heading", { name: "API workspace run detail" }),
    ).toBeInTheDocument();
  });

  it("Save button disabled when title blank", async () => {
    mockPatchWorkspaceRun.mockReset();

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
    const titleInput = screen.getByTestId("workspace-run-menu-title-input");
    const saveButton = screen.getByTestId("workspace-run-menu-save");

    fireEvent.change(titleInput, { target: { value: "   " } });

    expect(saveButton).toBeDisabled();
    fireEvent.click(saveButton);
    expect(mockPatchWorkspaceRun).not.toHaveBeenCalled();
  });

  it("PATCH payload still only contains title/pinned/scopeLocked from run menu saves", async () => {
    mockPatchWorkspaceRun.mockReset();
    mockPatchWorkspaceRun.mockResolvedValue(
      buildWorkspaceRunDetail({
        id: "run-created-1",
        title: "Allowlisted title",
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
    fireEvent.change(screen.getByTestId("workspace-run-menu-title-input"), {
      target: { value: "Allowlisted title" },
    });
    fireEvent.click(screen.getByTestId("workspace-run-menu-save"));

    await waitFor(() => {
      expect(mockPatchWorkspaceRun).toHaveBeenCalledTimes(1);
    });
    expect(mockPatchWorkspaceRun.mock.calls[0][0]).toEqual({
      runId: "run-created-1",
      title: "Allowlisted title",
      pinned: false,
      scopeLocked: false,
    });
    expect(Object.keys(mockPatchWorkspaceRun.mock.calls[0][0]).sort()).toEqual([
      "pinned",
      "runId",
      "scopeLocked",
      "title",
    ]);
    expectPayloadToExcludeUnsupportedSchemaFields(
      mockPatchWorkspaceRun.mock.calls[0][0],
    );
  });

  it("saves the exact trimmed run menu title without falling back to the old title", async () => {
    mockPatchWorkspaceRun.mockReset();
    mockPatchWorkspaceRun.mockResolvedValue(
      buildWorkspaceRunDetail({
        id: "run-created-1",
        title: "codex-browser-regression-renamed-run-menu",
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
    fireEvent.change(screen.getByTestId("workspace-run-menu-title-input"), {
      target: { value: "codex-browser-regression-renamed-run-menu" },
    });
    fireEvent.click(screen.getByTestId("workspace-run-menu-save"));

    await waitFor(() => {
      expect(mockPatchWorkspaceRun).toHaveBeenCalledTimes(1);
    });
    expect(mockPatchWorkspaceRun.mock.calls[0][0]).toEqual({
      runId: "run-created-1",
      title: "codex-browser-regression-renamed-run-menu",
      pinned: false,
      scopeLocked: false,
    });
  });

  it("updates title from the run menu and refreshes detail/sidebar/topbar UI", async () => {
    mockPatchWorkspaceRun.mockReset();
    mockPatchWorkspaceRun.mockResolvedValueOnce({
      id: "run-created-1",
      flowId: "flow-1",
      sessionId: "default-session",
      title: "Renamed workspace run",
      status: "FAILED",
      tenantId: "tenant-1",
      environment: "STAGING · us-west-2",
      scope: "workspace_ro",
      parentRunId: null,
      createdAt: "2026-01-03T12:00:00Z",
      updatedAt: "2026-01-03T12:15:00Z",
      display: { topBarTitle: "Renamed workspace run", statusText: "FAILED" },
      runDisplayId: "run · patched",
      agentName: "patched_agent",
      agentPath: "patched_agent → responder",
      tenant: "tenant: finance",
      initiatedBy: "api-user@example.com",
    });

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("default-session", "Renamed workspace run", {
          runId: "run-created-1",
          isDefault: true,
        }),
      ]),
    );
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
    fireEvent.change(screen.getByLabelText("Rename run"), {
      target: { value: "Renamed workspace run" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(mockPatchWorkspaceRun).toHaveBeenCalledWith({
        runId: "run-created-1",
        title: "Renamed workspace run",
        pinned: false,
        scopeLocked: false,
      });
    });
    expectPayloadToExcludeUnsupportedSchemaFields(
      mockPatchWorkspaceRun.mock.calls[0][0],
    );
    expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
    expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    const refreshedSelectedRun = await findSessionButton(
      "Renamed workspace run",
    );
    expect(refreshedSelectedRun).toHaveAttribute(
      "data-run-id",
      "run-created-1",
    );
    expect(refreshedSelectedRun).toHaveAttribute("aria-current", "true");
    expect(screen.getAllByText("Renamed workspace run").length).toBeGreaterThan(
      1,
    );
    expect(screen.getAllByText("FAILED").length).toBeGreaterThan(0);
  });

  it("updates chrome, sidebar, header, and inspector when refetched run detail changes", async () => {
    let currentRunDetail = buildWorkspaceRunDetail({
      id: "run-created-1",
      title: "Initial refetch detail",
      status: "RUNNING",
      display: {
        topBarTitle: "Initial top bar detail",
        runHeaderChipValues: {
          runId: "run · api-detail",
          path: "api_detail_agent → responder",
        },
      },
    });

    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId && options?.enabled !== false
            ? currentRunDetail
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );
    mockRefetchWorkspaceRunDetail.mockImplementation(async () => ({
      data: currentRunDetail,
    }));

    const view = render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    expect(
      await screen.findByRole("heading", { name: "Initial refetch detail" }),
    ).toBeInTheDocument();

    currentRunDetail = buildWorkspaceRunDetail({
      id: "run-created-1",
      title: "Refetched workspace run",
      status: "FAILED",
      updatedAt: "2026-01-03T12:08:00Z",
      agentName: "refetched_detail_agent",
      agentPath: "refetched_detail_agent → reviewer",
      display: {
        topBarTitle: "Refetched top bar chrome",
        statusText: "FAILED",
        runHeaderChipValues: {
          runId: "run · api-detail",
          path: "refetched_detail_agent → reviewer",
        },
      },
    });

    await act(async () => {
      await mockRefetchWorkspaceRunDetail();
    });
    view.rerender(<AgentWorkspacePage />);

    expect(
      await screen.findByRole("heading", { name: "Refetched workspace run" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Refetched top bar chrome")).toBeInTheDocument();
    expect(screen.getAllByText("FAILED").length).toBeGreaterThan(0);

    const refetchedSession = await findSessionButton("Refetched workspace run");
    expect(refetchedSession).toHaveAttribute("data-run-id", "run-created-1");

    expect(screen.getByText("Title")).toBeInTheDocument();
    expect(
      screen.getAllByText("Refetched workspace run").length,
    ).toBeGreaterThan(1);
    expect(screen.getByText("Status")).toBeInTheDocument();
    expect(screen.getAllByText("FAILED").length).toBeGreaterThan(1);
  });

  it("updates pin and scope lock payloads after successful run menu actions", async () => {
    mockPatchWorkspaceRun.mockReset();
    mockPatchWorkspaceRun.mockResolvedValue(
      buildWorkspaceRunDetail({
        id: "run-created-1",
        title: "API workspace run detail",
      }),
    );

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
    fireEvent.click(screen.getByRole("button", { name: "Pin run" }));
    await waitFor(() => {
      expect(mockPatchWorkspaceRun).toHaveBeenCalledWith({
        runId: "run-created-1",
        title: "API workspace run detail",
        pinned: true,
        scopeLocked: false,
      });
    });
    expectPayloadToExcludeUnsupportedSchemaFields(
      mockPatchWorkspaceRun.mock.calls[0][0],
    );
  });

  it("rolls back optimistic run menu UI and alerts when a run menu update fails", async () => {
    mockPatchWorkspaceRun.mockReset();
    mockPatchWorkspaceRun.mockRejectedValueOnce(new Error("Patch failed"));

    render(<AgentWorkspacePage />);

    await bindDefaultSessionToWorkspaceRun();
    fireEvent.click(screen.getByRole("button", { name: "Open run menu" }));
    fireEvent.change(screen.getByLabelText("Rename run"), {
      target: { value: "Optimistic title" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    await waitFor(() => {
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Unable to update run",
        list: ["Patch failed"],
      });
    });
    expectPayloadToExcludeUnsupportedSchemaFields(
      mockPatchWorkspaceRun.mock.calls[0][0],
    );
    expect(
      screen.getByRole("heading", { name: "API workspace run detail" }),
    ).toBeInTheDocument();
    expect(screen.getByLabelText("Rename run")).toHaveValue("Optimistic title");
  });

  it("debounces sidebar search before refetching shared sessions with q", async () => {
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockClear();

    jest.useFakeTimers();

    try {
      fireEvent.change(
        screen.getByRole("textbox", { name: "Search runs, agents" }),
        { target: { value: "revenue agent" } },
      );

      expectLastSharedSessionQueryParams({ q: undefined, status: undefined });
      expect(mockGetSharedWorkspaceSessions).not.toHaveBeenCalled();

      await act(async () => {
        jest.advanceTimersByTime(249);
      });

      expect(mockGetSharedWorkspaceSessions).not.toHaveBeenCalled();

      await act(async () => {
        jest.advanceTimersByTime(1);
      });

      expectLastSharedSessionQueryParams({
        q: "revenue agent",
        status: undefined,
      });
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    } finally {
      jest.useRealTimers();
    }
  });

  it.each([
    ["Active", ["RUNNING"]],
    ["Pending", ["PENDING", "BLOCKED"]],
    ["Failed", ["FAILED"]],
  ])(
    "maps the %s sidebar filter to shared session status params",
    async (filterLabel, expectedStatus) => {
      render(<AgentWorkspacePage />);

      await findSessionButton("Default Session");
      mockUseGetSharedWorkspaceSessions.mockClear();
      mockGetSharedWorkspaceSessions.mockClear();

      fireEvent.click(screen.getByRole("tab", { name: filterLabel }));

      await waitFor(() => {
        expectLastSharedSessionQueryParams({
          q: undefined,
          status: expectedStatus,
        });
        expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
      });
    },
  );

  it("removes the shared session status filter when All is clicked", async () => {
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));

    await waitFor(() => {
      expectLastSharedSessionQueryParams({
        q: undefined,
        status: ["FAILED"],
      });
    });

    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockClear();

    fireEvent.click(screen.getByRole("tab", { name: "All" }));

    await waitFor(() => {
      expectLastSharedSessionQueryParams({ q: undefined, status: undefined });
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });
  });

  it.each([
    { modifier: "ctrlKey", platform: "Win32" },
    { modifier: "metaKey", platform: "MacIntel" },
  ] as const)(
    "focuses the RunSidebar search input with $modifier on $platform from a safe target",
    async ({ modifier, platform }) => {
      const restorePlatform = mockNavigatorPlatform(platform);

      try {
        render(<AgentWorkspacePage />);

        await findSessionButton("Default Session");

        const searchInput = screen.getByTestId("run-sidebar-search-input");
        expect(searchInput).not.toHaveFocus();

        fireEvent.keyDown(document.body, { key: "k", [modifier]: true });

        expect(searchInput).toHaveFocus();
      } finally {
        restorePlatform();
      }
    },
  );

  it("does not focus the RunSidebar search input with Ctrl+K on macOS", async () => {
    const restorePlatform = mockNavigatorPlatform("MacIntel");

    try {
      render(<AgentWorkspacePage />);

      await findSessionButton("Default Session");

      const searchInput = screen.getByTestId("run-sidebar-search-input");

      fireEvent.keyDown(document.body, { key: "k", ctrlKey: true });

      expect(searchInput).not.toHaveFocus();
    } finally {
      restorePlatform();
    }
  });

  it("does not steal focus from the workspace prompt input when the preferred shortcut is pressed there", async () => {
    const restorePlatform = mockNavigatorPlatform("Win32");

    try {
      render(<AgentWorkspacePage />);

      await findSessionButton("Default Session");

      const promptInput = screen.getByTestId(
        "workspace-prompt-input",
      ) as HTMLTextAreaElement;
      fireEvent.change(promptInput, { target: { value: "Draft prompt" } });
      promptInput.focus();

      fireEvent.keyDown(promptInput, { key: "k", ctrlKey: true });

      expect(promptInput).toHaveFocus();
      expect(promptInput).toHaveValue("Draft prompt");

      fireEvent.change(promptInput, { target: { value: "Draft promptk" } });
      expect(promptInput).toHaveValue("Draft promptk");
    } finally {
      restorePlatform();
    }
  });

  it("does not initialize the owner/private create-run hook", async () => {
    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(mockSetCurrentFlow).toHaveBeenCalledWith(publicFlow);
    });

    expect(mockUsePostCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
    expect(mockCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
  });

  it("shows a loading state before rendering sessions after shared session list resolution", async () => {
    const sharedSessions = createDeferred<{
      data: {
        items: Array<Record<string, unknown>>;
        nextCursor: string | null;
      };
    }>();
    mockGetSharedWorkspaceSessions.mockReturnValueOnce(sharedSessions.promise);

    render(<AgentWorkspacePage />);

    expect(await screen.findByText("Loading sessions...")).toBeInTheDocument();
    expect(querySessionButton("Default Session")).toBeUndefined();

    sharedSessions.resolve({
      data: {
        items: [
          {
            id: "persisted-session",
            title: "Persisted shared session",
            hasMessages: true,
            runId: "run-persisted-1",
            status: "RUNNING",
            agentName: "Revenue agent",
            updatedAt: "2026-01-03T12:00:00Z",
            timeLabel: "2m",
            isDefault: false,
          },
        ],
        nextCursor: null,
      },
    });

    await findSessionButton("Persisted shared session");
    expect(getSessionButton("Default Session")).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(mockUsePostCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
    expect(mockCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
  });

  it("maps shared sessions and selects the backend default session first", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          {
            id: "recent-session",
            title: "Recent persisted session",
            hasMessages: true,
            runId: "run-recent-1",
            status: "RUNNING",
            agentName: "Revenue agent",
            updatedAt: "2026-01-03T12:00:00Z",
            timeLabel: "2m",
            isDefault: false,
          },
          {
            id: "default-session",
            title: "Default Session",
            hasMessages: false,
            runId: null,
            status: null,
            agentName: "Public Flow",
            updatedAt: null,
            timeLabel: "—",
            isDefault: true,
          },
        ],
        nextCursor: null,
      },
    });

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });

    await findSessionButton("Recent persisted session");
    const sessions = await screen.findAllByTestId("workspace-session-item");
    expect(
      within(sessions[0]).getByText("Default Session"),
    ).toBeInTheDocument();
    expect(
      within(sessions[1]).getByText("Recent persisted session"),
    ).toBeInTheDocument();
    expect(sessions[0]).toHaveAttribute("aria-current", "true");
    expect(sessions[1]).toHaveAttribute("data-run-id", "run-recent-1");
    expect(sessions[1]).toHaveTextContent("Revenue agent · 2m");
  });

  it("adds and selects a local Default Session shell when shared sessions omit a backend default", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          {
            id: "recent-session",
            title: "Recent persisted session",
            hasMessages: true,
            runId: "run-recent-1",
            status: "COMPLETED",
            agentName: "Revenue agent",
            updatedAt: "2026-01-03T12:00:00Z",
            timeLabel: "2m",
            isDefault: false,
          },
        ],
        nextCursor: null,
      },
    });

    render(<AgentWorkspacePage />);

    await findSessionButton("Recent persisted session");
    const sessions = await screen.findAllByTestId("workspace-session-item");
    expect(
      within(sessions[0]).getByText("Default Session"),
    ).toBeInTheDocument();
    expect(
      within(sessions[1]).getByText("Recent persisted session"),
    ).toBeInTheDocument();
    expect(sessions[0]).toHaveAttribute("aria-current", "true");
    expect(sessions[0]).not.toHaveAttribute("data-run-id");
  });

  it("shows Load more when shared sessions return a next cursor", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session", "Persisted shared session")],
        "cursor-2",
      ),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted shared session");

    expect(
      screen.getByRole("button", { name: "Load more" }),
    ).toBeInTheDocument();
  });

  it("loads more filtered shared sessions with the next cursor and appends deduplicated results", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-1", "Persisted session one")],
        "cursor-1",
      ),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");
    expect(
      screen.getByRole("button", { name: "Load more" }),
    ).toBeInTheDocument();

    jest.useFakeTimers();
    try {
      fireEvent.change(
        screen.getByRole("textbox", { name: "Search runs, agents" }),
        { target: { value: "revenue" } },
      );

      await act(async () => {
        jest.advanceTimersByTime(250);
      });
    } finally {
      jest.useRealTimers();
    }

    fireEvent.click(screen.getByRole("tab", { name: "Active" }));

    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({
          cursor: "cursor-1",
          q: "revenue",
          status: ["RUNNING"],
          limit: 50,
        }),
        { enabled: false, retry: false },
      );
    });

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse(
        [
          buildSharedSession("persisted-session-1", "Persisted session one"),
          buildSharedSession("persisted-session-2", "Persisted session two"),
        ],
        null,
      ),
    );

    fireEvent.click(screen.getByRole("button", { name: "Load more" }));

    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({
          cursor: "cursor-1",
          q: "revenue",
          status: ["RUNNING"],
          limit: 50,
        }),
        { enabled: false, retry: false },
      );
    });

    await findSessionButton("Persisted session two");
    expect(
      screen
        .getAllByTestId("workspace-session-item")
        .filter((item) => within(item).queryByText("Persisted session one")),
    ).toHaveLength(1);
    expect(
      screen.queryByRole("button", { name: "Load more" }),
    ).not.toBeInTheDocument();
  });

  it("loads the next cursor page and appends its returned session", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-1", "Persisted session one")],
        "cursor-2",
      ),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({ cursor: "cursor-2" }),
        { enabled: false, retry: false },
      );
    });

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-session-2", "Persisted session two"),
      ]),
    );

    fireEvent.click(screen.getByRole("button", { name: "Load more" }));

    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({ cursor: "cursor-2" }),
        { enabled: false, retry: false },
      );
    });
    expect(
      await findSessionButton("Persisted session two"),
    ).toBeInTheDocument();
    expect(getSessionButton("Persisted session one")).toBeInTheDocument();
  });

  it("deduplicates shared sessions returned by subsequent cursor pages", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-1", "Persisted session one")],
        "cursor-2",
      ),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");

    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-session-1", "Persisted session one"),
        buildSharedSession("persisted-session-2", "Persisted session two"),
      ]),
    );

    fireEvent.click(screen.getByRole("button", { name: "Load more" }));

    await findSessionButton("Persisted session two");
    expect(
      screen
        .getAllByTestId("workspace-session-item")
        .filter((item) => within(item).queryByText("Persisted session one")),
    ).toHaveLength(1);
  });

  it("shows an empty search state when filtered shared sessions return no matches", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-session-1", "Persisted session one"),
      ]),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([]),
    );

    jest.useFakeTimers();
    try {
      fireEvent.change(
        screen.getByRole("textbox", { name: "Search runs, agents" }),
        { target: { value: "no matches" } },
      );

      await act(async () => {
        jest.advanceTimersByTime(250);
      });
    } finally {
      jest.useRealTimers();
    }

    expect(
      await screen.findByText(
        "No sessions match the current search or filter.",
      ),
    ).toBeInTheDocument();
    expect(querySessionButton("Persisted session one")).toBeUndefined();
    expect(querySessionButton("Default Session")).toBeUndefined();
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({ q: "no matches", cursor: undefined }),
        { enabled: false, retry: false },
      );
    });
  });

  it("does not render stale or default sessions when a shared status filter returns no matches", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-running", "Running persisted session", {
          status: "RUNNING",
        }),
      ]),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Running persisted session");

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([]),
    );

    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));

    expect(
      await screen.findByText(
        "No sessions match the current search or filter.",
      ),
    ).toBeInTheDocument();
    expect(querySessionButton("Running persisted session")).toBeUndefined();
    expect(querySessionButton("Default Session")).toBeUndefined();
    expect(
      screen.queryByTestId("workspace-session-item"),
    ).not.toBeInTheDocument();
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({ status: ["FAILED"], cursor: undefined }),
        { enabled: false, retry: false },
      );
    });
  });

  it("refetches filtered shared sessions after a parsed session rename event", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-running", "Running persisted session", {
          runId: "run-persisted-running",
          status: "RUNNING",
        }),
      ]),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Running persisted session");
    await bindDefaultSessionToWorkspaceRun();
    const source = await getActiveMockEventSource();

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-running", "Running persisted session", {
          runId: "run-persisted-running",
          status: "RUNNING",
        }),
      ]),
    );

    fireEvent.click(screen.getByRole("tab", { name: "Active" }));

    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([]),
    );

    await emitWorkspaceStreamEvent(source, "session.renamed", {
      session: {
        id: "persisted-running",
        title: "Renamed persisted session",
        run_id: "run-persisted-running",
      },
    });

    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });
    expect(querySessionButton("Renamed persisted session")).toBeUndefined();
    expect(querySessionButton("Running persisted session")).toBeUndefined();
    expect(
      await screen.findByText(
        "No sessions match the current search or filter.",
      ),
    ).toBeInTheDocument();
  });

  it("resets cursor-page sessions and omits cursor when sidebar search changes", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-1", "Persisted session one")],
        "cursor-2",
      ),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");

    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-session-2", "Persisted session two"),
      ]),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await findSessionButton("Persisted session two");

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("fresh-search-session", "Fresh search session"),
      ]),
    );

    jest.useFakeTimers();
    try {
      fireEvent.change(
        screen.getByRole("textbox", { name: "Search runs, agents" }),
        { target: { value: "fresh" } },
      );

      await act(async () => {
        jest.advanceTimersByTime(250);
      });

      await findSessionButton("Fresh search session");
    } finally {
      jest.useRealTimers();
    }

    expect(querySessionButton("Persisted session one")).toBeUndefined();
    expect(querySessionButton("Persisted session two")).toBeUndefined();
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({ q: "fresh", cursor: undefined }),
        { enabled: false, retry: false },
      );
    });
  });

  it("resets cursor-page sessions and omits cursor when sidebar status filter changes", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-1", "Persisted session one")],
        "cursor-2",
      ),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");

    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-session-2", "Persisted session two"),
      ]),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await findSessionButton("Persisted session two");

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("fresh-failed-session", "Fresh failed session", {
          status: "FAILED",
        }),
      ]),
    );

    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));

    await findSessionButton("Fresh failed session");

    expect(querySessionButton("Persisted session one")).toBeUndefined();
    expect(querySessionButton("Persisted session two")).toBeUndefined();
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({ status: ["FAILED"], cursor: undefined }),
        { enabled: false, retry: false },
      );
    });
  });

  it("omits the previous load-more cursor when search and status filters change", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-1", "Persisted session one")],
        "cursor-2",
      ),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");

    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-2", "Persisted session two")],
        "cursor-3",
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await findSessionButton("Persisted session two");

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([]),
    );

    jest.useFakeTimers();
    try {
      fireEvent.change(
        screen.getByRole("textbox", { name: "Search runs, agents" }),
        { target: { value: "codex-browser-test-no-match" } },
      );
      fireEvent.click(screen.getByRole("tab", { name: "Failed" }));

      await act(async () => {
        jest.advanceTimersByTime(250);
      });
    } finally {
      jest.useRealTimers();
    }

    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({
          q: "codex-browser-test-no-match",
          status: ["FAILED"],
          limit: 50,
          cursor: undefined,
        }),
        { enabled: false, retry: false },
      );
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });
  });

  it("refreshes shared persistence search and filters without injecting local Default Session into no-match results", async () => {
    const sourceFlowId = "8358e20e-55dc-49f7-bd30-cb69ad601cce";
    mockRouteParams = { id: sourceFlowId };
    mockGetFlow.mockImplementation(({ id }: { id: string }) =>
      Promise.resolve({
        ...publicFlow,
        id,
      }),
    );
    const persistedSessions = [
      buildSharedSession(
        "persisted-running-session",
        "Running persisted session",
        {
          status: "RUNNING",
        },
      ),
      buildSharedSession(
        "persisted-pending-session",
        "Pending persisted session",
        {
          status: "PENDING",
        },
      ),
      buildSharedSession(
        "persisted-blocked-session",
        "Blocked persisted session",
        {
          status: "BLOCKED",
        },
      ),
      buildSharedSession(
        "persisted-completed-session",
        "Completed persisted session",
        {
          status: "COMPLETED",
        },
      ),
      buildSharedSession(
        "persisted-failed-session",
        "Failed persisted session",
        {
          status: "FAILED",
        },
      ),
    ];
    const persistedTitles = persistedSessions.map((session) =>
      String(session.title),
    );

    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(persistedSessions),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Failed persisted session");

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([]),
    );

    jest.useFakeTimers();
    try {
      fireEvent.change(
        screen.getByRole("textbox", { name: "Search runs, agents" }),
        { target: { value: "codex-browser-test-no-match" } },
      );

      await act(async () => {
        jest.advanceTimersByTime(250);
      });
    } finally {
      jest.useRealTimers();
    }

    expect(
      await screen.findByText(
        "No sessions match the current search or filter.",
      ),
    ).toBeInTheDocument();
    for (const title of persistedTitles) {
      expect(querySessionButton(title)).toBeUndefined();
    }
    expect(querySessionButton("Default Session")).toBeUndefined();
    expect(
      screen.queryByTestId("workspace-session-item"),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Rename session Default Session/ }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Delete session Default Session/ }),
    ).not.toBeInTheDocument();
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId,
          q: "codex-browser-test-no-match",
          limit: 50,
          cursor: undefined,
        }),
        { enabled: false, retry: false },
      );
    });

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession(
          "persisted-failed-session",
          "Failed persisted session",
          {
            status: "FAILED",
          },
        ),
      ]),
    );

    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));

    expect(
      await screen.findByText(
        "No sessions match the current search or filter.",
      ),
    ).toBeInTheDocument();
    expect(querySessionButton("Failed persisted session")).toBeUndefined();
    expect(querySessionButton("Default Session")).toBeUndefined();
    expect(querySessionButton("Running persisted session")).toBeUndefined();
    expect(querySessionButton("Pending persisted session")).toBeUndefined();
    expect(querySessionButton("Blocked persisted session")).toBeUndefined();
    expect(querySessionButton("Completed persisted session")).toBeUndefined();
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId,
          q: "codex-browser-test-no-match",
          status: ["FAILED"],
          cursor: undefined,
        }),
        { enabled: false, retry: false },
      );
    });

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse(persistedSessions),
    );

    fireEvent.change(
      screen.getByRole("textbox", { name: "Search runs, agents" }),
      { target: { value: "" } },
    );
    fireEvent.click(screen.getByRole("tab", { name: "All" }));

    jest.useFakeTimers();
    try {
      await act(async () => {
        jest.advanceTimersByTime(250);
      });
    } finally {
      jest.useRealTimers();
    }

    await findSessionButton("Completed persisted session");
    for (const title of persistedTitles) {
      expect(getSessionButton(title)).toBeInTheDocument();
      expect(
        screen
          .getAllByTestId("workspace-session-item")
          .filter((item) => within(item).queryByText(title)),
      ).toHaveLength(1);
    }
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId,
          q: "codex-browser-test-no-match",
          status: undefined,
          cursor: undefined,
        }),
        { enabled: false, retry: false },
      );
    });
  });

  it("preserves a local New run shell when filtered shared sessions refresh", async () => {
    const sourceFlowId = "8358e20e-55dc-49f7-bd30-cb69ad601cce";
    mockRouteParams = { id: sourceFlowId };
    mockGetFlow.mockImplementation(({ id }: { id: string }) =>
      Promise.resolve({
        ...publicFlow,
        id,
      }),
    );
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession(
          "persisted-running-session",
          "Running persisted session",
          {
            status: "RUNNING",
          },
        ),
        buildSharedSession(
          "persisted-completed-session",
          "Completed persisted session",
          {
            status: "COMPLETED",
          },
        ),
      ]),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Running persisted session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    await findSessionButton("New run");

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession(
          "persisted-failed-session",
          "Failed persisted session",
          {
            status: "FAILED",
          },
        ),
      ]),
    );

    fireEvent.click(screen.getByRole("tab", { name: "Failed" }));

    await findSessionButton("Failed persisted session");
    expect(querySessionButton("New run")).toBeUndefined();
    expect(querySessionButton("Running persisted session")).toBeUndefined();
    expect(querySessionButton("Completed persisted session")).toBeUndefined();
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId,
          status: ["FAILED"],
          cursor: undefined,
        }),
        { enabled: false, retry: false },
      );
    });
  });

  it("resets cursor-page sessions and omits cursor when the source flow id changes", async () => {
    mockGetFlow.mockImplementation(({ id }: { id: string }) =>
      Promise.resolve({
        ...publicFlow,
        id,
        name: id === "flow-2" ? "Second Flow" : "Public Flow",
      }),
    );
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-1", "Persisted session one")],
        "cursor-2",
      ),
    );

    const { rerender } = render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");

    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-session-2", "Persisted session two"),
      ]),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await findSessionButton("Persisted session two");

    mockGetSharedWorkspaceSessions.mockClear();
    mockUseGetSharedWorkspaceSessions.mockClear();
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("fresh-source-session", "Fresh source session"),
      ]),
    );

    mockRouteParams = { id: "flow-2" };
    rerender(<AgentWorkspacePage />);

    await findSessionButton("Fresh source session");

    expect(querySessionButton("Persisted session one")).toBeUndefined();
    expect(querySessionButton("Persisted session two")).toBeUndefined();
    await waitFor(() => {
      expect(mockUseGetSharedWorkspaceSessions).toHaveBeenCalledWith(
        expect.objectContaining({ sourceFlowId: "flow-2", cursor: undefined }),
        { enabled: false, retry: false },
      );
    });
  });

  it("keeps Default Session first when non-default shared session pages append", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-1", "Persisted session one")],
        "cursor-2",
      ),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");

    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-session-2", "Persisted session two"),
      ]),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));
    await findSessionButton("Persisted session two");

    const sessions = screen.getAllByTestId("workspace-session-item");
    expect(
      within(sessions[0]).getByText("Default Session"),
    ).toBeInTheDocument();
  });

  it("preserves a local New run shell when a shared session page appends", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse(
        [buildSharedSession("persisted-session-1", "Persisted session one")],
        "cursor-2",
      ),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted session one");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    await findSessionButton("New run");

    mockGetSharedWorkspaceSessions.mockResolvedValueOnce(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-session-2", "Persisted session two"),
      ]),
    );
    fireEvent.click(screen.getByRole("button", { name: "Load more" }));

    await findSessionButton("Persisted session two");
    expect(getSessionButton("New run")).toBeInTheDocument();
  });

  it("keeps shared session list 403 visitors on a local Default Session", async () => {
    mockGetSharedWorkspaceSessions.mockRejectedValueOnce({
      response: { status: 403 },
    });

    render(<AgentWorkspacePage />);

    const defaultSession = await findSessionButton("Default Session");
    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });

    expect(defaultSession).toHaveAttribute("aria-current", "true");
    expect(defaultSession).not.toHaveAttribute("data-run-id");
    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalled();
    expect(mockUsePostCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
    expect(mockCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
  });

  it("shows the local-only persistence note instead of session errors for identity-gated shared sessions", async () => {
    mockSharedWorkspaceSessionsQueryState = {
      error: new Error("Request failed with status code 403"),
    };
    mockGetSharedWorkspaceSessions.mockRejectedValueOnce({
      response: { status: 403 },
    });

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });

    expect(
      await screen.findByText("Sign in to persist workspace runs."),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Could not load sessions"),
    ).not.toBeInTheDocument();
  });

  it("keeps the workspace mounted and exposes non-identity shared session errors", async () => {
    mockSharedWorkspaceSessionsQueryState = {
      error: new Error("Shared sessions are temporarily unavailable"),
    };
    mockGetSharedWorkspaceSessions.mockRejectedValueOnce({
      response: { status: 500 },
    });

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });

    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Default Session" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Could not load sessions")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Retry" })).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalled();
  });

  it("submits no-run anonymous sessions without creating shared workspace runs", async () => {
    mockGetSharedWorkspaceSessions.mockRejectedValueOnce({
      response: { status: 403 },
    });

    render(<AgentWorkspacePage />);

    const defaultSession = await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    fireEvent.change(textarea, {
      target: { value: "Start shared workspace" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(textarea.value).toBe("");
    });

    expect(mockSetErrorData).not.toHaveBeenCalledWith({
      title: "Unable to start workspace run",
      list: ["Sign in required to persist Agent Workspace runs."],
    });
    expect(mockCreateSharedWorkspaceRun).not.toHaveBeenCalled();
    expect(mockCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
    expect(defaultSession).toHaveAttribute("aria-current", "true");
    expect(defaultSession).not.toHaveAttribute("data-run-id");
  });

  it("initializes a local Default Session without bound run data", async () => {
    render(<AgentWorkspacePage />);

    const defaultSession = await findSessionButton("Default Session");

    expect(defaultSession).toHaveAttribute("aria-current", "true");
    expect(defaultSession).not.toHaveAttribute("data-run-id");
    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(screen.getByText("Local session")).toBeInTheDocument();
    expect(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
    ).toBeInTheDocument();
  });

  it("creates and selects a local New run shell with no runId", async () => {
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");

    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));

    const newRunSession = (
      await screen.findAllByTestId("workspace-session-item")
    ).find((item) => within(item).queryByText("New run"));

    expect(newRunSession).toBeDefined();

    expect(newRunSession).toHaveAttribute("aria-current", "true");
    expect(newRunSession).not.toHaveAttribute("data-run-id");
    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "New run" }),
    ).toBeInTheDocument();
  });

  it("promotes a local shell using the canonical response session id across reload", async () => {
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-canonical-session",
      sessionId: "persisted-session-from-api",
      status: "RUNNING",
      title: "New run",
    });
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-canonical-session" && options?.enabled !== false
            ? { items: [], nextCursor: null }
            : undefined,
        isLoading: false,
        error: null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );

    const { unmount } = render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    await findSessionButton("New run");

    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "Start canonical session" } },
    );
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(getSessionButton("New run")).toHaveAttribute(
        "data-run-id",
        "run-canonical-session",
      );
    });
    expect(getSessionButton("New run")).toHaveAttribute("aria-current", "true");
    expect(window.localStorage.getItem(getSelectedSessionStorageKey())).toBe(
      "persisted-session-from-api",
    );
    expect(window.localStorage.getItem(getSelectedRunStorageKey())).toBe(
      "run-canonical-session",
    );
    expect(mockConversationHookSelectedSessionIds).toContain(
      "persisted-session-from-api",
    );
    await waitFor(() => {
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: [
        "useConversationMessages",
        "flow-1",
        "persisted-session-from-api",
      ],
    });
    expect(mockQueryClient.invalidateQueries).not.toHaveBeenCalledWith({
      queryKey: [
        "useConversationMessages",
        "flow-1",
        "local-workspace-session-generated-client-id",
      ],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-canonical-session"],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTopBar", "run-canonical-session"],
    });

    unmount();
    jest.clearAllMocks();
    mockConversationHookSelectedSessionIds.length = 0;
    mockGetSharedWorkspaceSessions.mockResolvedValue(
      buildSharedSessionsResponse([
        buildSharedSession("persisted-session-from-api", "New run", {
          runId: "run-canonical-session",
        }),
      ]),
    );

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(getSessionButton("New run")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    await waitFor(() => {
      expect(mockUseGetWorkspaceRunMessages).toHaveBeenCalledWith(
        { runId: "run-canonical-session", limit: 50, order_by: "timestamp" },
        { enabled: true, retry: false },
      );
    });
    expect(mockConversationHookSelectedSessionIds).toContain(
      "persisted-session-from-api",
    );
  });

  it("migrates a selected local shell to the canonical streamed message session id", async () => {
    const localShellSessionId = "local-workspace-session-generated-client-id";
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-stream-canonical-session",
      sessionId: localShellSessionId,
      status: "RUNNING",
      title: "New run",
    });
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "optimistic-local-prompt",
        sessionId: localShellSessionId,
        text: "Optimistic local prompt",
      }) as ConversationMessage,
    ]);

    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    await findSessionButton("New run");

    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "Start stream canonical session" } },
    );
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(getSessionButton("New run")).toHaveAttribute(
        "data-run-id",
        "run-stream-canonical-session",
      );
    });
    const source = await getActiveMockEventSource();

    await emitWorkspaceStreamEvent(source, "message.created", {
      runId: "run-stream-canonical-session",
      message: buildWorkspaceRunMessage({
        id: "streamed-canonical-message",
        sessionId: "canonical-stream-session",
        text: "Canonical streamed answer",
        actor: "assistant",
        sender: "assistant",
        senderName: "assistant",
      }),
    });

    await waitFor(() => {
      expect(window.localStorage.getItem(getSelectedSessionStorageKey())).toBe(
        "canonical-stream-session",
      );
    });
    expect(window.localStorage.getItem(getSelectedRunStorageKey())).toBe(
      "run-stream-canonical-session",
    );
    expect(getSessionButton("New run")).toHaveAttribute(
      "data-run-id",
      "run-stream-canonical-session",
    );
    expect(getSessionButton("New run")).toHaveAttribute("aria-current", "true");
    expect(mockConversationHookSelectedSessionIds).toContain(
      "canonical-stream-session",
    );
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useConversationMessages", "flow-1", localShellSessionId],
    });
    expect(mockQueryClient.setQueryData).toHaveBeenCalledWith(
      ["useConversationMessages", "flow-1", "canonical-stream-session"],
      expect.any(Function),
    );
    expect(mockConversationMessages).toEqual(
      expect.arrayContaining([
        expect.objectContaining({
          id: "optimistic-local-prompt",
          sessionId: "canonical-stream-session",
        }),
        expect.objectContaining({
          id: "streamed-canonical-message",
          sessionId: "canonical-stream-session",
        }),
      ]),
    );
  });

  it("promotes a local New run first prompt and renders the persisted user message", async () => {
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-new-initial",
      sessionId: "local-workspace-session-generated-client-id",
      status: "RUNNING",
      title: "New run",
    });
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-new-initial" && options?.enabled !== false
            ? {
                items: [
                  buildWorkspaceRunMessage({
                    id: "new-run-initial-message",
                    sessionId: "local-workspace-session-generated-client-id",
                    text: "Start from New run",
                  }),
                ],
                nextCursor: null,
              }
            : undefined,
        isLoading: false,
        error:
          params.runId === "run-new-initial" && options?.enabled !== false
            ? {
                name: "CanceledError",
                code: "ERR_CANCELED",
                message: "canceled",
              }
            : null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    const newRunSession = await findSessionButton("New run");

    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "Start from New run" } },
    );
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId: "flow-1",
          sessionId: "local-workspace-session-generated-client-id",
          title: "New run",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    await waitFor(() => {
      expect(mockStreamWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-new-initial",
          text: "Start from New run",
          files: [],
          agentName: "Public Flow",
          signal: expect.any(AbortSignal),
          onEvent: expect.any(Function),
        }),
      );
    });
    expect(
      mockCreateSharedWorkspaceRun.mock.invocationCallOrder[0],
    ).toBeLessThan(mockStreamWorkspaceRunMessage.mock.invocationCallOrder[0]);
    await waitFor(() => {
      expect(newRunSession).toHaveAttribute("data-run-id", "run-new-initial");
    });
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "new-run-initial-message",
        sessionId: "local-workspace-session-generated-client-id",
        text: "Start from New run",
      }) as ConversationMessage,
    ]);

    expect(screen.getByText("Start from New run")).toBeInTheDocument();
    expect(
      screen.queryByText("Could not load conversation messages."),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("canceled")).not.toBeInTheDocument();
  });

  it("suppresses canceled message errors while switching sessions but keeps real errors visible", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          buildSharedSession("default-session", "Default Session", {
            runId: "run-default-1",
            isDefault: true,
          }),
        ],
        nextCursor: null,
      },
    });
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-new-switch",
      sessionId: "local-workspace-session-generated-client-id",
      status: "RUNNING",
      title: "New run",
    });
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => {
        if (params.runId === "run-new-switch" && options?.enabled !== false) {
          return {
            data: {
              items: [
                buildWorkspaceRunMessage({
                  id: "new-switch-message",
                  sessionId: "local-workspace-session-generated-client-id",
                  text: "Switching should keep this message",
                }),
              ],
              nextCursor: null,
            },
            isLoading: false,
            error: {
              name: "CanceledError",
              code: "ERR_CANCELED",
              message: "canceled",
            },
            refetch: mockRefetchWorkspaceRunMessages,
          };
        }

        return {
          data:
            params.runId === "run-default-1" && options?.enabled !== false
              ? { items: [], nextCursor: null }
              : undefined,
          isLoading: false,
          error:
            params.runId === "run-default-1" && options?.enabled !== false
              ? new Error("Network unavailable")
              : null,
          refetch: mockRefetchWorkspaceRunMessages,
        };
      },
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    const newRunSession = await findSessionButton("New run");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "Switching should keep this message" } },
    );
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(newRunSession).toHaveAttribute("data-run-id", "run-new-switch");
    });
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "new-switch-message",
        sessionId: "local-workspace-session-generated-client-id",
        text: "Switching should keep this message",
      }) as ConversationMessage,
    ]);
    expect(
      screen.getByText("Switching should keep this message"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Could not load conversation messages."),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("canceled")).not.toBeInTheDocument();

    mockConversationMessagesError = new Error("Network unavailable");
    setMockConversationMessages([]);
    fireEvent.click(getSessionButton("Default Session"));

    expect(
      await screen.findByText("Could not load conversation messages."),
    ).toBeInTheDocument();
    expect(screen.getByText("Network unavailable")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it("selects a local session and keeps the workspace prompt-ready", async () => {
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    fireEvent.click(getSessionButton("Default Session"));

    expect(getSessionButton("Default Session")).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
    ).toBeInTheDocument();
  });

  it("loads and renders workspace run detail for the promoted run id", async () => {
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-promoted-detail",
      sessionId: "default-session",
      status: "RUNNING",
      title: "Default Session",
    });
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-promoted-detail" && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: "run-promoted-detail",
                title: "Returned run detail title",
                runDisplayId: "run · promoted-detail",
                agentName: "returned_detail_agent",
                agentPath: "returned_detail_agent → finalizer",
                events: [
                  {
                    id: "returned-event-1",
                    timestamp: "2026-01-03T12:05:00Z",
                    actor: "user",
                    summary: "Returned detail prompt",
                  },
                ],
              })
            : undefined,
        isLoading: false,
      }),
    );
    mockUseGetWorkspaceRunTopBar.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data: undefined,
        isLoading: false,
        isFetching: false,
        refetch: mockRefetchWorkspaceRunTopBar,
      }),
    );
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-promoted-detail" && options?.enabled !== false
            ? {
                items: [
                  buildWorkspaceRunMessage({
                    id: "promoted-message-1",
                    sessionId: "default-session",
                    text: "Returned message from messages hook",
                  }),
                ],
                nextCursor: null,
              }
            : undefined,
        isLoading: false,
        error: null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "Start detail-backed run" } },
    );
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId: "flow-1",
          sessionId: "default-session",
          title: "Default Session",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    await waitFor(() => {
      expect(mockUseGetWorkspaceRunDetail).toHaveBeenCalledWith(
        { runId: "run-promoted-detail" },
        { enabled: true, retry: false },
      );
    });

    expect(
      await screen.findByRole("heading", { name: "Returned run detail title" }),
    ).toBeInTheDocument();
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "promoted-message-1",
        sessionId: "default-session",
        text: "Returned message from messages hook",
      }) as ConversationMessage,
    ]);
    expect(
      screen.getByText("Returned message from messages hook"),
    ).toBeInTheDocument();
    expect(
      screen.queryByText("Returned detail prompt"),
    ).not.toBeInTheDocument();
    expect(screen.getAllByText("returned_detail_agent").length).toBeGreaterThan(
      0,
    );
    expect(screen.queryByText("Q3 revenue analysis")).not.toBeInTheDocument();
  });

  it("promotes the local Default Session to a persisted workspace run from composer Send", async () => {
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-created-from-default-session",
      sessionId: "default-session",
      status: "RUNNING",
      title: "Default Session",
    });

    render(<AgentWorkspacePage />);

    const defaultSession = await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "Start default run" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId: "flow-1",
          sessionId: "default-session",
          title: "Default Session",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(1);
    // usePostCreateSharedWorkspaceRun posts this payload to
    // POST /api/v1/workspace/shared/flows/{source_flow_id}/runs.

    await waitFor(() => {
      expect(defaultSession).toHaveAttribute(
        "data-run-id",
        "run-created-from-default-session",
      );
    });
    await waitFor(() => {
      expect(textarea.value).toBe("");
    });
  });

  it("promotes the local Default Session to a persisted workspace run from TopBar Run", async () => {
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-created-from-topbar",
      sessionId: "default-session",
      status: "RUNNING",
      title: "Default Session",
    });

    render(<AgentWorkspacePage />);

    const defaultSession = await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    fireEvent.change(textarea, {
      target: { value: "Start default run from topbar" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Run prompt" }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId: "flow-1",
          sessionId: "default-session",
          title: "Default Session",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(1);
    // usePostCreateSharedWorkspaceRun posts this payload to
    // POST /api/v1/workspace/shared/flows/{source_flow_id}/runs.

    await waitFor(() => {
      expect(defaultSession).toHaveAttribute(
        "data-run-id",
        "run-created-from-topbar",
      );
    });
    await waitFor(() => {
      expect(textarea.value).toBe("");
    });
  });

  it("promotes the selected local session to a persisted workspace run on first prompt", async () => {
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-created-from-local-session",
      sessionId: "local-workspace-session-generated-client-id",
      status: "RUNNING",
      title: "Renamed local session",
    });

    const user = userEvent.setup();
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    await user.click(screen.getByRole("button", { name: "Create new run" }));
    await findSessionButton("New run");
    await user.click(
      screen.getByRole("button", { name: /Rename session New run/ }),
    );
    const renameInput = await screen.findByTestId(
      "workspace-session-rename-input",
    );
    await user.clear(renameInput);
    await user.type(renameInput, "Renamed local session");
    await user.click(
      await screen.findByRole("button", { name: /Save session New run/i }),
    );

    await waitFor(() => {
      expect(getSessionButton("Renamed local session")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
    const selectedLocalSession = getSessionButton("Renamed local session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    });

    fireEvent.change(textarea, { target: { value: "Start workspace run" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId: "flow-1",
          sessionId: "local-workspace-session-generated-client-id",
          title: "Renamed local session",
          signal: expect.any(AbortSignal),
        }),
      );
    });

    const createRunPayload = mockCreateSharedWorkspaceRun.mock.calls[0][0];
    expect(createRunPayload).not.toHaveProperty("initialMessage");
    expect(createRunPayload).not.toHaveProperty("files");
    expect(createRunPayload).not.toHaveProperty("evidenceScopeId");
    expect(createRunPayload).not.toHaveProperty("agentName");

    await waitFor(() => {
      expect(selectedLocalSession).toHaveAttribute(
        "data-run-id",
        "run-created-from-local-session",
      );
    });
    expect(selectedLocalSession).toHaveAttribute("aria-current", "true");
    await waitFor(() => {
      expect(
        screen.queryByTestId("empty-workspace-session"),
      ).not.toBeInTheDocument();
    });
    expect(mockUsePostCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
    expect(mockCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
  });

  it("creates a shared run for the shared sessions flow and renders the persisted first prompt once", async () => {
    const sharedSourceFlowId = "8358e20e-55dc-49f7-bd30-cb69ad601cce";
    const firstPrompt =
      "codex-browser-test: first prompt duplicate fix validation";
    const persistedUserMessage = buildWorkspaceRunMessage({
      id: "persisted-first-prompt-message",
      sessionId: "local-workspace-session-generated-client-id",
      text: firstPrompt,
      actor: "user",
      sender: "User",
      senderName: "User",
      timestamp: "2026-01-03T12:04:00Z",
    });
    let messageQueryData = {
      items: [] as WorkspaceRunMessageRead[],
      nextCursor: null,
    };

    mockRouteParams = { id: sharedSourceFlowId };
    mockGetFlow.mockResolvedValueOnce({
      ...publicFlow,
      id: sharedSourceFlowId,
      name: "Shared Sessions Flow",
    });
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-shared-first-prompt",
      sessionId: "local-workspace-session-generated-client-id",
      status: "RUNNING",
      title: "New run",
    });
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          {
            id: "123e4567-e89b-12d3-a456-426614174000",
            scope: "user",
            label: "user",
            runCount: 1,
          },
        ],
      },
      error: null,
      isError: false,
      isLoading: false,
      refetch: jest.fn(),
    });
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-shared-first-prompt" &&
          options?.enabled !== false
            ? messageQueryData
            : undefined,
        isLoading: false,
        error: null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );
    mockQueryClient.setQueriesData.mockImplementation((filters, updater) => {
      const conversationUpdate = applyMockConversationQueryUpdate(
        filters,
        updater,
      );
      if (conversationUpdate.handled) return conversationUpdate.value;
      messageQueryData = updater(messageQueryData) ?? messageQueryData;
      return messageQueryData;
    });
    mockRefetchWorkspaceRunMessages.mockImplementationOnce(async () => {
      messageQueryData = { items: [persistedUserMessage], nextCursor: null };
      return { data: messageQueryData };
    });
    mockSendWorkspaceRunMessage.mockImplementationOnce(async (payload) => {
      await new Promise((resolve) => setTimeout(resolve, 0));
      payload.onEvent?.({
        type: "message.created",
        data: JSON.stringify({
          type: "message.created",
          runId: "run-shared-first-prompt",
          payload: { message: persistedUserMessage },
        }),
      });

      return { runId: "run-shared-first-prompt" };
    });

    const view = render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    await findSessionButton("New run");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: firstPrompt } },
    );
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId: sharedSourceFlowId,
          sessionId: "local-workspace-session-generated-client-id",
          title: "New run",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    const createRunPayload = mockCreateSharedWorkspaceRun.mock.calls[0][0];
    expect(createRunPayload).not.toHaveProperty("initialMessage");
    expect(createRunPayload).not.toHaveProperty("files");
    expect(createRunPayload).not.toHaveProperty("evidenceScopeId");
    expect(createRunPayload).not.toHaveProperty("agentName");

    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-shared-first-prompt",
          text: firstPrompt,
          files: [],
          agentName: "Shared Sessions Flow",
          signal: expect.any(AbortSignal),
          onEvent: expect.any(Function),
        }),
      );
    });
    await waitFor(() => {
      expect(mockRefetchWorkspaceRunMessages).toHaveBeenCalledTimes(1);
    });
    expect(await mockRefetchWorkspaceRunMessages.mock.results[0].value).toEqual(
      { data: { items: [persistedUserMessage], nextCursor: null } },
    );

    view.rerender(<AgentWorkspacePage />);

    const conversation = screen.getByTestId("conversation-centered-column");
    expect(within(conversation).getAllByText(firstPrompt)).toHaveLength(1);
    expect(
      screen
        .getAllByTestId("workspace-message")
        .filter((message) => within(message).queryByText(firstPrompt)),
    ).toHaveLength(1);
  });

  it("keeps the first prompt in the composer when shared-run streaming fails", async () => {
    const sharedSourceFlowId = "8358e20e-55dc-49f7-bd30-cb69ad601cce";
    const firstPrompt =
      "codex-browser-test: first prompt duplicate fix validation";

    mockRouteParams = { id: sharedSourceFlowId };
    mockGetFlow.mockResolvedValueOnce({
      ...publicFlow,
      id: sharedSourceFlowId,
      name: "Shared Sessions Flow",
    });
    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-shared-stream-failure",
      sessionId: "local-workspace-session-generated-client-id",
      status: "RUNNING",
      title: "New run",
    });
    mockSendWorkspaceRunMessage.mockRejectedValueOnce(
      new Error("Stream failed before the user message persisted"),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    await findSessionButton("New run");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: firstPrompt } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId: sharedSourceFlowId,
          sessionId: "local-workspace-session-generated-client-id",
          title: "New run",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-shared-stream-failure",
          text: firstPrompt,
          signal: expect.any(AbortSignal),
        }),
      );
    });
    await waitFor(() => {
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Unable to send workspace message",
        list: ["Stream failed before the user message persisted"],
      });
    });

    expect(textarea.value).toBe(firstPrompt);
  });

  it("creates one shared run then streams the first local prompt into one user message and assistant output", async () => {
    let messageQueryData = {
      items: [] as WorkspaceRunMessageRead[],
      nextCursor: null,
    };
    const completeAssistantMessage = createDeferred<void>();

    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-streamed-first-prompt",
      sessionId: "local-workspace-session-generated-client-id",
      status: "RUNNING",
      title: "New run",
    });
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-streamed-first-prompt" &&
          options?.enabled !== false
            ? messageQueryData
            : undefined,
        isLoading: false,
        error: null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );
    mockQueryClient.setQueriesData.mockImplementation((filters, updater) => {
      const conversationUpdate = applyMockConversationQueryUpdate(
        filters,
        updater,
      );
      if (conversationUpdate.handled) return conversationUpdate.value;
      messageQueryData = updater(messageQueryData) ?? messageQueryData;
      return messageQueryData;
    });
    mockSendWorkspaceRunMessage.mockImplementationOnce(async (payload) => {
      payload.onEvent?.({
        type: "message.created",
        data: JSON.stringify({
          type: "message.created",
          runId: "run-streamed-first-prompt",
          payload: {
            message: buildWorkspaceRunMessage({
              id: "first-user-message",
              sessionId: "local-workspace-session-generated-client-id",
              text: "First streamed local prompt",
              actor: "user",
              sender: "User",
              senderName: "User",
            }),
          },
        }),
      });
      payload.onEvent?.({
        type: "message.delta",
        data: JSON.stringify({
          type: "message.delta",
          runId: "run-streamed-first-prompt",
          payload: {
            messageId: "assistant-message-1",
            sessionId: "local-workspace-session-generated-client-id",
            delta: "Assistant delta",
          },
        }),
      });

      await completeAssistantMessage.promise;

      payload.onEvent?.({
        type: "message.completed",
        data: JSON.stringify({
          type: "message.completed",
          runId: "run-streamed-first-prompt",
          payload: {
            message: buildWorkspaceRunMessage({
              id: "assistant-message-1",
              sessionId: "local-workspace-session-generated-client-id",
              text: "Assistant completed message",
              actor: "assistant",
              sender: "assistant",
              senderName: "api_detail_agent",
            }),
          },
        }),
      });

      return { runId: payload.runId };
    });

    const view = render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    const newRunSession = await findSessionButton("New run");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "First streamed local prompt" } },
    );
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(1);
    });
    expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
      expect.objectContaining({
        sourceFlowId: "flow-1",
        sessionId: "local-workspace-session-generated-client-id",
        title: "New run",
        signal: expect.any(AbortSignal),
      }),
    );
    expect(mockCreateSharedWorkspaceRun.mock.calls[0][0]).not.toHaveProperty(
      "initialMessage",
    );

    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-streamed-first-prompt",
          text: "First streamed local prompt",
          files: [],
          agentName: "Public Flow",
          signal: expect.any(AbortSignal),
          onEvent: expect.any(Function),
        }),
      );
    });
    view.rerender(<AgentWorkspacePage />);

    expect(
      messageQueryData.items.filter((message) => message.actor === "user"),
    ).toHaveLength(1);
    expect(messageQueryData.items[0]).toMatchObject({
      id: "first-user-message",
      sessionId: "local-workspace-session-generated-client-id",
      text: "First streamed local prompt",
    });
    expect(await screen.findByText("Assistant delta")).toBeInTheDocument();
    expect(newRunSession).toHaveAttribute(
      "data-run-id",
      "run-streamed-first-prompt",
    );

    await act(async () => {
      completeAssistantMessage.resolve();
    });
    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledTimes(1);
    });
    view.rerender(<AgentWorkspacePage />);

    expect(
      await screen.findByText("Assistant completed message"),
    ).toBeInTheDocument();
    expect(messageQueryData.items).toHaveLength(2);
    expect(
      messageQueryData.items.filter((message) => message.actor === "user"),
    ).toHaveLength(1);
    expect(messageQueryData.items[1]).toMatchObject({
      id: "assistant-message-1",
      sessionId: "local-workspace-session-generated-client-id",
      text: "Assistant completed message",
    });
  });

  it("keeps a failed local-session promotion retryable", async () => {
    mockCreateSharedWorkspaceRun.mockRejectedValueOnce(
      new Error("Network unavailable"),
    );
    render(<AgentWorkspacePage />);

    const defaultSession = await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "Start workspace run" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          sourceFlowId: "flow-1",
          sessionId: "default-session",
          title: "Default Session",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    await waitFor(() => {
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Unable to start workspace run",
        list: ["Network unavailable"],
      });
    });

    expect(defaultSession).toBeInTheDocument();
    expect(defaultSession).toHaveAttribute("aria-current", "true");
    expect(defaultSession).not.toHaveAttribute("data-run-id");
    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(textarea.value).toBe("Start workspace run");

    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-created-after-retry",
      sessionId: "default-session",
      status: "RUNNING",
      title: "Default Session",
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(defaultSession).toHaveAttribute(
        "data-run-id",
        "run-created-after-retry",
      );
    });
    await waitFor(() => {
      expect(
        (
          screen.getByRole("textbox", {
            name: "Continue run prompt",
          }) as HTMLTextAreaElement
        ).value,
      ).toBe("");
    });
  });

  it("keeps canceled local-session promotion retryable without showing an error", async () => {
    const cancellationError = new Error("Request canceled");
    cancellationError.name = "CanceledError";
    mockCreateSharedWorkspaceRun.mockRejectedValueOnce(cancellationError);

    render(<AgentWorkspacePage />);

    const defaultSession = await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "Start workspace run" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(1);
    });

    expect(mockSetErrorData).not.toHaveBeenCalled();
    expect(defaultSession).toHaveAttribute("aria-current", "true");
    expect(defaultSession).not.toHaveAttribute("data-run-id");
    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(textarea.value).toBe("Start workspace run");

    mockCreateSharedWorkspaceRun.mockResolvedValueOnce({
      id: "run-created-after-cancel-retry",
      sessionId: "default-session",
      status: "RUNNING",
      title: "Default Session",
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(2);
    });
    await waitFor(() => {
      expect(defaultSession).toHaveAttribute(
        "data-run-id",
        "run-created-after-cancel-retry",
      );
    });
  });

  it("ignores duplicate in-flight promotions for the selected local session", async () => {
    let resolveCreateRun: (value: {
      id: string;
      sessionId: string;
      status: string;
      title: string;
    }) => void;
    mockCreateSharedWorkspaceRun.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveCreateRun = resolve;
        }),
    );

    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    });

    fireEvent.change(textarea, { target: { value: "Start workspace run" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(1);
    });

    resolveCreateRun!({
      id: "run-created-1",
      sessionId: "default-session",
      status: "RUNNING",
      title: "Default Session",
    });

    await waitFor(() => {
      expect(getSessionButton("Default Session")).toHaveAttribute(
        "data-run-id",
        "run-created-1",
      );
    });
  });

  it("disables local initial prompt submission while create-run is pending", async () => {
    mockIsCreatingSharedWorkspaceRun = true;

    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    });
    const sendButton = screen.getByTestId("workspace-prompt-send");

    fireEvent.change(textarea, { target: { value: "Start while pending" } });

    expect(sendButton).toBeDisabled();
    fireEvent.click(sendButton);
    fireEvent.keyDown(textarea, { key: "Enter", ctrlKey: true });

    expect(mockCreateSharedWorkspaceRun).not.toHaveBeenCalled();
  });

  it("disables persisted run message submission while a message is pending", async () => {
    mockIsSendingWorkspaceRunMessage = true;
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          buildSharedSession("persisted-1", "Persisted shared session", {
            runId: "run-persisted-1",
            isLocalShell: false,
            status: "RUNNING",
          }),
        ],
        nextCursor: null,
      },
    });
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-persisted-1" && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: "run-persisted-1",
                status: "RUNNING",
                display: { statusText: "RUNNING" },
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    const persistedSession = await findSessionButton(
      "Persisted shared session",
    );
    fireEvent.click(persistedSession);

    await screen.findByTestId("workspace-run-detail");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    });
    const sendButton = screen.getByTestId("workspace-prompt-send");

    fireEvent.change(textarea, {
      target: { value: "Follow up while pending" },
    });

    expect(sendButton).toBeDisabled();
    fireEvent.click(sendButton);
    fireEvent.keyDown(textarea, { key: "Enter", metaKey: true });

    expect(mockSendWorkspaceRunMessage).not.toHaveBeenCalled();
  });

  it("continues an already-bound session without creating a duplicate workspace run", async () => {
    mockUseGetWorkspaceEvidenceScopes.mockReturnValue({
      data: {
        items: [
          {
            id: "123e4567-e89b-12d3-a456-426614174000",
            scope: "finance_curated",
            tenantId: null,
            runCount: 2,
          },
          {
            id: "223e4567-e89b-12d3-a456-426614174000",
            scope: "legal_review",
            tenantId: null,
            runCount: 1,
          },
        ],
      },
      isLoading: false,
    });
    mockUseGetWorkspaceRunTopBar.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data: undefined,
        isLoading: false,
        isFetching: false,
        refetch: mockRefetchWorkspaceRunTopBar,
      }),
    );
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-created-1" && options?.enabled !== false
            ? {
                items: [
                  buildWorkspaceRunMessage({
                    id: "bound-hook-message",
                    text: "Existing bound message from messages hook",
                  }),
                ],
                nextCursor: null,
              }
            : undefined,
        isLoading: false,
        error: null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    });

    fireEvent.change(textarea, { target: { value: "First prompt" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(1);
    });
    await waitFor(() => {
      expect(getSessionButton("Default Session")).toHaveAttribute(
        "data-run-id",
        "run-created-1",
      );
    });

    const followUpFile = new File(["evidence"], "follow-up.csv", {
      type: "text/csv",
    });
    openWorkspaceComposerToolsMenu();
    fireEvent.click(screen.getByTestId("workspace-tools-attach-files"));
    fireEvent.change(screen.getByTestId("workspace-attachment-input"), {
      target: { files: [followUpFile] },
    });
    await screen.findByText(/follow-up.csv/);

    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      {
        target: { value: "Follow-up prompt" },
      },
    );
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-created-1",
          text: "Follow-up prompt",
          files: ["flow/follow-up.csv"],
          agentName: "api_detail_agent",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(1);
    expect(getSessionButton("Default Session")).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(
      screen.queryByTestId("empty-workspace-session"),
    ).not.toBeInTheDocument();
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "bound-hook-message",
        sessionId: "default-session",
        text: "Existing bound message from messages hook",
      }) as ConversationMessage,
    ]);
    expect(
      screen.getByText("Existing bound message from messages hook"),
    ).toBeInTheDocument();
    expect(screen.getAllByTestId("workspace-message")).toHaveLength(1);
    expect(screen.getByTestId("workspace-message")).not.toHaveTextContent(
      "Follow-up prompt",
    );
  });

  it("submits follow-up prompts for a persisted shared session through the message endpoint", async () => {
    let submittedPersistedFollowUp = false;
    mockSendWorkspaceRunMessage.mockImplementationOnce(async () => {
      submittedPersistedFollowUp = true;
      return {
        id: "message-persisted-1",
        sessionId: "persisted-session",
        timestamp: "2026-01-03T12:04:00Z",
        actor: "user",
        sender: "User",
        senderName: "User",
        text: "Persisted follow-up prompt",
        files: [],
        error: false,
        edit: false,
        category: "message",
        contentBlocks: [],
        executionMetadata: {
          runId: "run-persisted-1",
          runStatus: "RUNNING",
        },
      };
    });
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          {
            id: "persisted-session",
            title: "Persisted shared session",
            hasMessages: true,
            runId: "run-persisted-1",
            status: "PENDING",
            agentName: "Revenue agent",
            updatedAt: "2026-01-03T12:00:00Z",
            timeLabel: "2m",
            isDefault: false,
          },
        ],
        nextCursor: null,
      },
    });
    mockUseGetWorkspaceRunTopBar.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data: undefined,
        isLoading: false,
        isFetching: false,
        refetch: mockRefetchWorkspaceRunTopBar,
      }),
    );
    mockUseGetWorkspaceRunMessages.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-persisted-1" && options?.enabled !== false
            ? {
                items: submittedPersistedFollowUp
                  ? [
                      buildWorkspaceRunMessage({
                        id: "message-persisted-1",
                        sessionId: "persisted-session",
                        text: "Persisted follow-up prompt",
                      }),
                    ]
                  : [],
                nextCursor: null,
              }
            : undefined,
        isLoading: false,
        error: null,
        refetch: mockRefetchWorkspaceRunMessages,
      }),
    );

    const view = render(<AgentWorkspacePage />);

    const persistedSession = await findSessionButton(
      "Persisted shared session",
    );
    fireEvent.click(persistedSession);

    await waitFor(() => {
      expect(mockUseGetWorkspaceRunDetail).toHaveBeenCalledWith(
        { runId: "run-persisted-1" },
        { enabled: true, retry: false },
      );
      expect(mockUseGetWorkspaceRunMessages).toHaveBeenCalledWith(
        { runId: "run-persisted-1", limit: 50, order_by: "timestamp" },
        { enabled: true, retry: false },
      );
    });

    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "Persisted follow-up prompt" } },
    );
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockStreamWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-persisted-1",
          text: "Persisted follow-up prompt",
          files: [],
          agentName: "api_detail_agent",
          signal: expect.any(AbortSignal),
          onEvent: expect.any(Function),
        }),
      );
    });
    expect(mockCreateSharedWorkspaceRun).not.toHaveBeenCalled();
    expect(mockCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
    expect(persistedSession).toHaveAttribute("data-run-id", "run-persisted-1");
    expect(mockRefetchWorkspaceRunMessages).not.toHaveBeenCalled();
    setMockConversationMessages([
      buildWorkspaceRunMessage({
        id: "message-persisted-1",
        sessionId: "persisted-session",
        text: "Persisted follow-up prompt",
      }) as ConversationMessage,
    ]);
    view.rerender(<AgentWorkspacePage />);
    expect(screen.getByText("Persisted follow-up prompt")).toBeInTheDocument();
    expect(
      screen.queryByText("Could not load conversation messages."),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("canceled")).not.toBeInTheDocument();
    expect(screen.getAllByTestId("workspace-message")).toHaveLength(1);
  });

  it("ignores canceled persisted run prompts without erroring or refetching messages", async () => {
    await setupPersistedWorkspaceSession();
    mockSetErrorData.mockClear();
    mockSetSuccessData.mockClear();
    mockRefetchWorkspaceRunMessages.mockClear();

    const cancellationError = new Error("Request aborted");
    cancellationError.name = "AbortError";
    mockSendWorkspaceRunMessage.mockRejectedValueOnce(cancellationError);

    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Canceled follow-up" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-persisted-1",
          text: "Canceled follow-up",
          signal: expect.any(AbortSignal),
        }),
      );
    });

    expect(mockSetErrorData).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunMessages).toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunEvents).toHaveBeenCalled();
    expect(textarea.value).toBe("Canceled follow-up");
  });

  it.each(["PENDING", "RUNNING", "BLOCKED"] as const)(
    "cancels a selected persisted %s run when no prompt request is in flight",
    async (status) => {
      await setupPersistedWorkspaceSession(status);

      fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

      await waitFor(() => {
        expect(mockCancelWorkspaceRun).toHaveBeenCalledWith({
          runId: "run-persisted-1",
        });
      });
      expect(mockCancelWorkspaceRun).toHaveBeenCalledTimes(1);
      expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
    },
  );

  it.each(["COMPLETED", "FAILED"] as const)(
    "disables Stop and does not cancel a selected persisted %s run",
    async (status) => {
      await setupPersistedWorkspaceSession(status);

      const topBarStop = screen.getByRole("button", { name: "Stop run" });
      expect(topBarStop).toBeDisabled();
      expect(
        screen.queryByTestId("workspace-prompt-stop"),
      ).not.toBeInTheDocument();

      fireEvent.click(topBarStop);
      expect(mockCancelWorkspaceRun).not.toHaveBeenCalled();
    },
  );

  it("updates the matching sidebar session status after cancellation succeeds", async () => {
    mockCancelWorkspaceRun.mockResolvedValueOnce({
      status: "FAILED",
      run: {
        id: "run-persisted-1",
        status: "FAILED",
        title: "Persisted shared session",
      },
    });
    const session = await setupPersistedWorkspaceSession("RUNNING");
    mockRefetchWorkspaceRunDetail.mockReturnValue(new Promise(() => undefined));
    mockGetSharedWorkspaceSessions.mockReturnValue(
      new Promise(() => undefined),
    );
    const statusIndicator = session.querySelector("span");
    expect(statusIndicator).toHaveStyle({ backgroundColor: "#2e6bf0" });

    fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

    await waitFor(() => {
      const matchingSession = screen
        .getAllByTestId("workspace-session-item")
        .find((item) => item.getAttribute("data-run-id") === "run-persisted-1");
      expect(matchingSession?.querySelector("span")).toHaveStyle({
        backgroundColor: "#dc2626",
      });
    });
  });

  it("refetches selected run and shared sessions after cancellation fails", async () => {
    mockCancelWorkspaceRun.mockRejectedValueOnce(new Error("Cancel failed"));
    await setupPersistedWorkspaceSession("RUNNING");
    mockRefetchWorkspaceRunDetail.mockClear();
    mockGetSharedWorkspaceSessions.mockClear();

    fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

    await waitFor(() => {
      expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
      expect(mockGetSharedWorkspaceSessions).toHaveBeenCalled();
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Unable to stop run",
        list: ["Cancel failed"],
      });
    });
  });

  it.each([
    ["TopBar Stop", () => screen.getByRole("button", { name: "Stop run" })],
    ["composer Stop", () => screen.getByTestId("workspace-prompt-stop")],
  ] as const)(
    "routes %s through persisted run cancellation",
    async (_label, getStop) => {
      await setupPersistedWorkspaceSession("RUNNING");

      fireEvent.click(getStop());

      await waitFor(() => {
        expect(mockCancelWorkspaceRun).toHaveBeenCalledWith({
          runId: "run-persisted-1",
        });
      });
      expect(mockCancelWorkspaceRun).toHaveBeenCalledTimes(1);
    },
  );

  it("aborts an in-flight shared create-run from TopBar Stop without promoting the local session", async () => {
    let capturedSignal: AbortSignal | undefined;
    mockCreateSharedWorkspaceRun.mockImplementationOnce((payload) => {
      capturedSignal = payload.signal;
      mockIsCreatingSharedWorkspaceRun = true;
      return new Promise(() => undefined);
    });

    render(<AgentWorkspacePage />);
    const defaultSession = await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "Cancel first prompt" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(capturedSignal).toBeDefined();
    });

    fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

    expect(capturedSignal?.aborted).toBe(true);
    expect(mockCancelWorkspaceRun).not.toHaveBeenCalled();
    expect(defaultSession).not.toHaveAttribute("data-run-id");
    expect(textarea.value).toBe("Cancel first prompt");
    expect(mockSetErrorData).not.toHaveBeenCalledWith(
      expect.objectContaining({ title: "Unable to start workspace run" }),
    );
    expect(mockSetErrorData).not.toHaveBeenCalledWith(
      expect.objectContaining({ title: "Unable to send workspace message" }),
    );
  });

  it("aborts an in-flight shared create-run started from TopBar Run without selecting the eventual response", async () => {
    let capturedSignal: AbortSignal | undefined;
    mockCreateSharedWorkspaceRun.mockImplementationOnce((payload) => {
      capturedSignal = payload.signal;
      mockIsCreatingSharedWorkspaceRun = true;
      return new Promise(() => undefined);
    });

    render(<AgentWorkspacePage />);
    const defaultSession = await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "Cancel topbar prompt" } });
    fireEvent.click(screen.getByRole("button", { name: "Run prompt" }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
        expect.objectContaining({
          signal: expect.any(AbortSignal),
        }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

    expect(capturedSignal?.aborted).toBe(true);
    expect(defaultSession).not.toHaveAttribute("data-run-id");
    expect(textarea.value).toBe("Cancel topbar prompt");
    expect(mockSetErrorData).not.toHaveBeenCalledWith(
      expect.objectContaining({ title: "Unable to start workspace run" }),
    );
  });

  it("aborts an in-flight persisted run message without appending optimistic messages or surfacing send failure", async () => {
    await setupPersistedWorkspaceSession();
    mockSetErrorData.mockClear();
    mockSetSuccessData.mockClear();
    let capturedSignal: AbortSignal | undefined;
    mockSendWorkspaceRunMessage.mockImplementationOnce((payload) => {
      capturedSignal = payload.signal;
      mockIsSendingWorkspaceRunMessage = true;
      return new Promise(() => undefined);
    });

    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Abort follow-up" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-persisted-1",
          text: "Abort follow-up",
          signal: expect.any(AbortSignal),
        }),
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

    expect(capturedSignal?.aborted).toBe(true);
    expect(textarea.value).toBe("Abort follow-up");
    expect(screen.queryAllByTestId("workspace-message")).toHaveLength(0);
    expect(mockRefetchWorkspaceRunMessages).not.toHaveBeenCalled();
    expect(mockSetErrorData).not.toHaveBeenCalledWith(
      expect.objectContaining({ title: "Unable to send workspace message" }),
    );
  });

  it("stops an active message stream, ignores later deltas, refreshes run data, and does not show the generic send alert", async () => {
    await setupPersistedWorkspaceSession();
    mockSetErrorData.mockClear();
    mockSetSuccessData.mockClear();
    mockRefetchWorkspaceRunMessages.mockClear();
    mockRefetchWorkspaceRunDetail.mockClear();
    mockRefetchWorkspaceRunTopBar.mockClear();
    mockRefetchWorkspaceRunEvents.mockClear();

    let capturedSignal: AbortSignal | undefined;
    let capturedOnEvent:
      | ((event: { type: string; data?: string; lastEventId?: string }) => void)
      | undefined;
    let setQueriesDataCalls = 0;
    let stoppedStreamingMessage: WorkspaceRunMessageRead | undefined;
    mockQueryClient.setQueriesData.mockImplementation((filters, updater) => {
      const conversationUpdate = applyMockConversationQueryUpdate(
        filters,
        updater,
      );
      if (conversationUpdate.handled) return conversationUpdate.value;
      setQueriesDataCalls += 1;
      if (typeof updater === "function") {
        const updatedMessages = updater({
          items: [
            buildWorkspaceRunMessage({
              id: "streaming-assistant-run-persisted-1",
              actor: "assistant",
              sender: "assistant",
              senderName: "assistant",
              text: "Partial",
              streaming: true,
              clientOnly: true,
            }),
          ],
          nextCursor: null,
        });
        stoppedStreamingMessage = updatedMessages?.items.find(
          (message) => message.streamStopped,
        );
      }
    });
    mockSendWorkspaceRunMessage.mockImplementationOnce((payload) => {
      capturedSignal = payload.signal;
      capturedOnEvent = payload.onEvent;
      mockIsSendingWorkspaceRunMessage = true;
      return new Promise((_, reject) => {
        payload.signal.addEventListener(
          "abort",
          () => {
            mockIsSendingWorkspaceRunMessage = false;
            reject(createAbortError());
          },
          { once: true },
        );
      });
    });

    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Abort streaming" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-persisted-1",
          text: "Abort streaming",
          signal: expect.any(AbortSignal),
          onEvent: expect.any(Function),
        }),
      );
    });

    act(() => {
      capturedOnEvent?.({
        type: "message.delta",
        data: JSON.stringify({
          type: "message.delta",
          runId: "run-persisted-1",
          payload: {
            runId: "run-persisted-1",
            messageId: "streaming-assistant-run-persisted-1",
            delta: " first",
          },
        }),
      });
    });
    expect(setQueriesDataCalls).toBeGreaterThan(0);
    const callsBeforeStop = setQueriesDataCalls;

    fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

    expect(capturedSignal?.aborted).toBe(true);
    expect(mockCancelWorkspaceRun).not.toHaveBeenCalled();

    act(() => {
      capturedOnEvent?.({
        type: "message.delta",
        data: JSON.stringify({
          type: "message.delta",
          runId: "run-persisted-1",
          payload: {
            runId: "run-persisted-1",
            messageId: "streaming-assistant-run-persisted-1",
            delta: " ignored",
          },
        }),
      });
    });
    expect(setQueriesDataCalls).toBe(callsBeforeStop);

    await waitFor(() => {
      expect(mockRefetchWorkspaceRunMessages).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunEvents).toHaveBeenCalled();
    });
    expect(stoppedStreamingMessage).toEqual(
      expect.objectContaining({
        id: "streaming-assistant-run-persisted-1",
        streaming: false,
        streamStopped: true,
      }),
    );
    expect(mockSetErrorData).not.toHaveBeenCalledWith(
      expect.objectContaining({ title: "Unable to send workspace message" }),
    );
  });

  it("routes composer Stop and TopBar Stop through the same active prompt abort controller", async () => {
    const abortSpy = jest.spyOn(AbortController.prototype, "abort");
    const capturedSignals: AbortSignal[] = [];
    mockCreateSharedWorkspaceRun.mockImplementation((payload) => {
      capturedSignals.push(payload.signal);
      mockIsCreatingSharedWorkspaceRun = true;
      return new Promise(() => undefined);
    });

    try {
      const { unmount } = render(<AgentWorkspacePage />);
      await findSessionButton("Default Session");
      const textarea = screen.getByRole("textbox", {
        name: "Continue run prompt",
      }) as HTMLTextAreaElement;

      fireEvent.change(textarea, {
        target: { value: "Composer shared stop" },
      });
      fireEvent.click(screen.getByRole("button", { name: /send/i }));
      await waitFor(() => expect(capturedSignals).toHaveLength(1));
      fireEvent.click(screen.getByTestId("workspace-prompt-stop"));

      expect(capturedSignals[0].aborted).toBe(true);

      mockIsCreatingSharedWorkspaceRun = false;
      const firstSignal = capturedSignals[0];
      unmount();

      render(<AgentWorkspacePage />);
      await findSessionButton("Default Session");
      const topbarTextarea = screen.getByRole("textbox", {
        name: "Continue run prompt",
      }) as HTMLTextAreaElement;
      fireEvent.change(topbarTextarea, {
        target: { value: "TopBar shared stop" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Run prompt" }));
      await waitFor(() => expect(capturedSignals).toHaveLength(2));
      fireEvent.click(screen.getByRole("button", { name: "Stop run" }));

      expect(capturedSignals[1]).not.toBe(firstSignal);
      expect(capturedSignals[1].aborted).toBe(true);
      expect(abortSpy).toHaveBeenCalledTimes(2);
      expect(mockSetErrorData).not.toHaveBeenCalledWith(
        expect.objectContaining({ title: "Unable to start workspace run" }),
      );
    } finally {
      abortSpy.mockRestore();
    }
  });

  it("treats duplicate Stop clicks as a single abort without alerting", async () => {
    const abortSpy = jest.spyOn(AbortController.prototype, "abort");
    let capturedSignal: AbortSignal | undefined;
    mockCreateSharedWorkspaceRun.mockImplementationOnce((payload) => {
      capturedSignal = payload.signal;
      mockIsCreatingSharedWorkspaceRun = true;
      return new Promise(() => undefined);
    });

    try {
      render(<AgentWorkspacePage />);
      await findSessionButton("Default Session");
      const textarea = screen.getByRole("textbox", {
        name: "Continue run prompt",
      }) as HTMLTextAreaElement;

      fireEvent.change(textarea, { target: { value: "Duplicate stop" } });
      fireEvent.click(screen.getByRole("button", { name: /send/i }));
      await waitFor(() => expect(capturedSignal).toBeDefined());

      const stopButton = screen.getByRole("button", { name: "Stop run" });
      fireEvent.click(stopButton);
      fireEvent.click(stopButton);

      expect(capturedSignal?.aborted).toBe(true);
      expect(abortSpy).toHaveBeenCalledTimes(1);
      expect(mockSetErrorData).not.toHaveBeenCalled();
    } finally {
      abortSpy.mockRestore();
    }
  });

  it("can submit again with a new abort signal after cancellation settles", async () => {
    const capturedSignals: AbortSignal[] = [];
    mockCreateSharedWorkspaceRun.mockImplementation((payload) => {
      capturedSignals.push(payload.signal);
      if (capturedSignals.length === 1) {
        mockIsCreatingSharedWorkspaceRun = true;
        return new Promise((_, reject) => {
          payload.signal.addEventListener(
            "abort",
            () => {
              mockIsCreatingSharedWorkspaceRun = false;
              reject(createAbortError());
            },
            { once: true },
          );
        });
      }

      return Promise.resolve({
        id: "run-created-after-cancel",
        sessionId: "default-session",
        status: "RUNNING",
        title: "Default Session",
      });
    });

    render(<AgentWorkspacePage />);
    await findSessionButton("Default Session");
    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;

    fireEvent.change(textarea, { target: { value: "Retry after cancel" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));
    await waitFor(() => expect(capturedSignals).toHaveLength(1));

    fireEvent.click(screen.getByRole("button", { name: "Stop run" }));
    await waitFor(() => expect(capturedSignals[0].aborted).toBe(true));
    await waitFor(() => expect(textarea.value).toBe("Retry after cancel"));

    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => expect(capturedSignals).toHaveLength(2));
    expect(capturedSignals[1]).not.toBe(capturedSignals[0]);
    expect(capturedSignals[1].aborted).toBe(false);
    expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(2);
    await waitFor(() => {
      expect(getSessionButton("Default Session")).toHaveAttribute(
        "data-run-id",
        "run-created-after-cancel",
      );
    });
    expect(mockSetErrorData).not.toHaveBeenCalledWith(
      expect.objectContaining({ title: "Unable to start workspace run" }),
    );
  });

  it("submits persisted run prompts from composer Send and TopBar Run with matching message payloads", async () => {
    await setupPersistedWorkspaceSession();
    const uploadedFileId = await uploadComposerFile("message-evidence.csv");

    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;
    fireEvent.change(textarea, {
      target: { value: "Composer persisted prompt" },
    });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledWith(
        expect.objectContaining({
          runId: "run-persisted-1",
          text: "Composer persisted prompt",
          files: [uploadedFileId],
          agentName: "Revenue agent",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    // usePostWorkspaceRunMessageStream posts this payload to
    // POST /api/v1/workspace/runs/{run_id}/messages/stream.
    await waitFor(() => {
      expect(textarea.value).toBe("");
    });

    const uploadedTopBarFileId = await uploadComposerFile(
      "topbar-evidence.csv",
    );
    fireEvent.change(textarea, {
      target: { value: "TopBar persisted prompt" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Run prompt" }));

    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenLastCalledWith(
        expect.objectContaining({
          runId: "run-persisted-1",
          text: "TopBar persisted prompt",
          files: [uploadedTopBarFileId],
          agentName: "Revenue agent",
          signal: expect.any(AbortSignal),
        }),
      );
    });
    expect(mockSendWorkspaceRunMessage).toHaveBeenCalledTimes(2);
    await waitFor(() => {
      expect(textarea.value).toBe("");
    });
  });

  it("preserves prompt text and pending files when composer Send fails", async () => {
    mockSendWorkspaceRunMessage.mockRejectedValueOnce(new Error("Send failed"));
    await setupPersistedWorkspaceSession();
    await uploadComposerFile("retry-evidence.csv");

    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Retry composer prompt" } });
    fireEvent.click(screen.getByRole("button", { name: /send/i }));

    await waitFor(() => {
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Unable to send workspace message",
        list: ["Send failed"],
      });
    });
    expect(textarea.value).toBe("Retry composer prompt");
    expect(screen.getAllByText(/retry-evidence.csv/).length).toBeGreaterThan(0);
  });

  it("preserves prompt text and pending files when TopBar Run fails", async () => {
    mockSendWorkspaceRunMessage.mockRejectedValueOnce(new Error("Run failed"));
    await setupPersistedWorkspaceSession();
    await uploadComposerFile("topbar-retry-evidence.csv");

    const textarea = screen.getByRole("textbox", {
      name: "Continue run prompt",
    }) as HTMLTextAreaElement;
    fireEvent.change(textarea, { target: { value: "Retry topbar prompt" } });
    fireEvent.click(screen.getByRole("button", { name: "Run prompt" }));

    await waitFor(() => {
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Unable to send workspace message",
        list: ["Run failed"],
      });
    });
    expect(textarea.value).toBe("Retry topbar prompt");
    expect(
      screen.getAllByText(/topbar-retry-evidence.csv/).length,
    ).toBeGreaterThan(0);
  });

  it("guards rapid composer send and TopBar Run clicks for a local Default Session promotion", async () => {
    const createRunDeferred = createDeferred<{
      id: string;
      sessionId: string;
      status: string;
      title: string;
    }>();
    mockCreateSharedWorkspaceRun.mockReturnValueOnce(createRunDeferred.promise);

    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "Local duplicate guard prompt" } },
    );

    fireEvent.click(screen.getByRole("button", { name: /send/i }));
    fireEvent.click(screen.getByRole("button", { name: "Run prompt" }));

    await waitFor(() => {
      expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledTimes(1);
    });
    expect(mockCreateSharedWorkspaceRun).toHaveBeenCalledWith(
      expect.objectContaining({
        sourceFlowId: "flow-1",
        sessionId: "default-session",
        title: "Default Session",
        signal: expect.any(AbortSignal),
      }),
    );

    createRunDeferred.resolve({
      id: "run-local-duplicate-guard",
      sessionId: "default-session",
      status: "RUNNING",
      title: "Default Session",
    });

    await waitFor(() => {
      expect(getSessionButton("Default Session")).toHaveAttribute(
        "data-run-id",
        "run-local-duplicate-guard",
      );
    });
  });

  it("refetches run detail, topbar, and events after resolving an approval", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          buildSharedSession("persisted-1", "Persisted shared session", {
            runId: "run-persisted-1",
            isLocalShell: false,
            status: "BLOCKED",
          }),
        ],
        nextCursor: null,
      },
    });
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-persisted-1" && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: "run-persisted-1",
                status: "BLOCKED",
                display: { statusText: "BLOCKED" },
                approval: {
                  id: "approval-pending-1",
                  pendingCount: 1,
                  title: "Review blocked action",
                  description: "Confirm before the agent continues",
                  recommendedAction: "approve",
                },
                uncertainty: {
                  reasons: ["Approval required before continuation"],
                },
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    const persistedSession = await findSessionButton(
      "Persisted shared session",
    );
    fireEvent.click(persistedSession);
    await screen.findByTestId("workspace-run-detail");

    const inspectorPanel = getInspectorPanel();
    fireEvent.click(
      within(inspectorPanel).getByRole("button", { name: "Approve" }),
    );

    await waitFor(() => {
      expect(mockResolveWorkspaceApproval).toHaveBeenCalledWith({
        approvalId: "approval-pending-1",
        action: "approve",
      });
    });
    await waitFor(() => {
      expect(mockRefetchWorkspaceRunDetail).toHaveBeenCalled();
      expect(mockRefetchWorkspaceRunTopBar).toHaveBeenCalled();
      expect(mockQueryClient.refetchQueries).toHaveBeenCalledWith({
        queryKey: ["useGetWorkspaceRunEvents", "run-persisted-1"],
      });
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunDetail", "run-persisted-1"],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunTopBar", "run-persisted-1"],
    });
    expect(mockQueryClient.invalidateQueries).toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunEvents", "run-persisted-1"],
    });
    expect(mockRefetchWorkspaceRunEvents).not.toHaveBeenCalled();
  });

  it("keeps the run UI stable and shows an approval resolve error when resolving fails", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          buildSharedSession("persisted-1", "Persisted shared session", {
            runId: "run-persisted-1",
            isLocalShell: false,
            status: "BLOCKED",
          }),
        ],
        nextCursor: null,
      },
    });
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-persisted-1" && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: "run-persisted-1",
                status: "BLOCKED",
                display: { statusText: "BLOCKED" },
                approval: {
                  id: "approval-pending-1",
                  pendingCount: 1,
                  title: "Review blocked action",
                  description: "Confirm before the agent continues",
                  recommendedAction: "approve",
                },
                uncertainty: {
                  reasons: ["Approval required before continuation"],
                },
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );
    mockResolveWorkspaceApproval.mockRejectedValueOnce(
      new Error("Approval resolve failed."),
    );

    render(<AgentWorkspacePage />);

    const persistedSession = await findSessionButton(
      "Persisted shared session",
    );
    fireEvent.click(persistedSession);
    const mainPanel = await screen.findByTestId("workspace-run-detail");
    const inspectorPanel = getInspectorPanel();

    fireEvent.click(
      within(inspectorPanel).getByRole("button", { name: "Deny" }),
    );

    await waitFor(() => {
      expect(mockResolveWorkspaceApproval).toHaveBeenCalledWith({
        approvalId: "approval-pending-1",
        action: "deny",
      });
    });
    expect(
      await within(inspectorPanel).findByText("Approval resolve failed."),
    ).toBeVisible();
    expect(
      within(inspectorPanel).getByText("Blocked / unresolved"),
    ).toBeVisible();
    expect(
      within(inspectorPanel).getByText("Review blocked action"),
    ).toBeVisible();
    expectMainConversationPrimary(mainPanel);
    expect(mockRefetchWorkspaceRunDetail).not.toHaveBeenCalled();
    expect(mockRefetchWorkspaceRunTopBar).not.toHaveBeenCalled();
    expect(mockQueryClient.refetchQueries).not.toHaveBeenCalledWith({
      queryKey: ["useGetWorkspaceRunEvents", "run-persisted-1"],
    });
  });

  it("guards rapid composer send and topbar run clicks for a persisted shared session", async () => {
    let resolveSendMessage: (value: WorkspaceRunMessageResponse) => void;
    mockSendWorkspaceRunMessage.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          resolveSendMessage = resolve;
        }),
    );
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          buildSharedSession("persisted-1", "Persisted shared session", {
            runId: "run-persisted-1",
            isLocalShell: false,
            status: "RUNNING",
          }),
        ],
        nextCursor: null,
      },
    });
    mockUseGetWorkspaceRunDetail.mockImplementation(
      (params: { runId?: string }, options?: { enabled?: boolean }) => ({
        data:
          params.runId === "run-persisted-1" && options?.enabled !== false
            ? buildWorkspaceRunDetail({
                id: "run-persisted-1",
                status: "RUNNING",
                display: { statusText: "RUNNING" },
              })
            : undefined,
        isLoading: false,
        refetch: mockRefetchWorkspaceRunDetail,
      }),
    );

    render(<AgentWorkspacePage />);

    const persistedSession = await findSessionButton(
      "Persisted shared session",
    );
    fireEvent.click(persistedSession);

    await screen.findByTestId("workspace-run-detail");
    fireEvent.change(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
      { target: { value: "Persisted duplicate guard prompt" } },
    );

    fireEvent.click(screen.getByRole("button", { name: /send/i }));
    fireEvent.click(screen.getByRole("button", { name: "Run prompt" }));

    await waitFor(() => {
      expect(mockSendWorkspaceRunMessage).toHaveBeenCalledTimes(1);
    });
    expect(mockSendWorkspaceRunMessage).toHaveBeenCalledWith(
      expect.objectContaining({
        runId: "run-persisted-1",
        text: "Persisted duplicate guard prompt",
        files: [],
        agentName: "api_detail_agent",
        signal: expect.any(AbortSignal),
      }),
    );

    resolveSendMessage!({
      id: "message-persisted-duplicate-guard",
      sessionId: "persisted-1",
      timestamp: "2026-01-03T12:04:00Z",
      actor: "user",
      sender: "User",
      senderName: "User",
      text: "Persisted duplicate guard prompt",
      files: [],
      error: false,
      edit: false,
      category: "message",
      contentBlocks: [],
      executionMetadata: {
        runId: "run-persisted-1",
        runStatus: "RUNNING",
      },
    });

    expect(mockRefetchWorkspaceRunMessages).not.toHaveBeenCalled();
  });

  it("guards duplicate New run clicks while local shell creation is in flight", async () => {
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");

    const createButton = screen.getByRole("button", { name: "Create new run" });
    fireEvent.click(createButton);
    fireEvent.click(createButton);

    await waitFor(() => {
      const newRunSessions = screen
        .getAllByTestId("workspace-session-item")
        .filter((item) => within(item).queryByText("New run"));

      expect(newRunSessions).toHaveLength(1);
    });
  });

  it("renames a non-default local session and updates the workspace UI", async () => {
    const user = userEvent.setup();
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    await user.click(screen.getByRole("button", { name: "Create new run" }));

    await findSessionButton("New run");
    await user.click(
      screen.getByRole("button", { name: /Rename session New run/ }),
    );
    const renameInput = await screen.findByTestId(
      "workspace-session-rename-input",
    );
    await user.clear(renameInput);
    await user.type(renameInput, "Renamed workspace run");
    await user.click(
      await screen.findByRole("button", { name: /Save session New run/i }),
    );

    expect(
      await screen.findByRole("heading", { name: "Renamed workspace run" }),
    ).toBeInTheDocument();
    expect(getSessionButton("Renamed workspace run")).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("saves a typed New run rename as exactly the new title", async () => {
    const user = userEvent.setup();
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    await user.click(screen.getByRole("button", { name: "Create new run" }));

    await findSessionButton("New run");
    await user.click(
      screen.getByRole("button", { name: /Rename session New run/ }),
    );

    const input = (await screen.findByTestId(
      "workspace-session-rename-input",
    )) as HTMLInputElement;
    await user.clear(input);
    await user.type(input, "Quarterly diligence{Enter}");

    expect(
      await screen.findByRole("heading", { name: "Quarterly diligence" }),
    ).toBeInTheDocument();
    expect(getSessionButton("Quarterly diligence")).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(querySessionButton("New runQuarterly diligence")).toBeUndefined();
    expect(querySessionButton("New run Quarterly diligence")).toBeUndefined();
    expect(
      screen.queryByRole("heading", { name: /^New run.*Quarterly diligence$/ }),
    ).not.toBeInTheDocument();
  });

  it("deletes the selected non-default session and falls back to Default Session", async () => {
    render(<AgentWorkspacePage />);

    await findSessionButton("Default Session");
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));

    expect(await findSessionButton("New run")).toHaveAttribute(
      "aria-current",
      "true",
    );

    fireEvent.click(
      screen.getByRole("button", { name: /Delete session New run/ }),
    );

    await waitFor(() => {
      expect(querySessionButton("New run")).toBeUndefined();
    });
    expect(getSessionButton("Default Session")).toHaveAttribute(
      "aria-current",
      "true",
    );
  });

  it("keeps Default Session stable and exposes clear instead of rename", async () => {
    render(<AgentWorkspacePage />);

    const defaultSession = await findSessionButton("Default Session");

    expect(defaultSession).toBeInTheDocument();
    expect(getSessionButton("Default Session")).toHaveAttribute(
      "aria-current",
      "true",
    );
    expect(
      screen.getByRole("button", { name: /Clear default session/ }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: /Rename session Default Session/ }),
    ).not.toBeInTheDocument();
  });

  it("renames a persisted shared session through the shared workspace API", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          {
            id: "persisted-session",
            title: "Persisted shared session",
            hasMessages: true,
            runId: "run-persisted-1",
            status: "RUNNING",
            agentName: "Revenue agent",
            updatedAt: "2026-01-03T12:00:00Z",
            timeLabel: "2m",
            isDefault: false,
          },
        ],
        nextCursor: null,
      },
    });

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted shared session");
    fireEvent.click(
      screen.getByRole("button", {
        name: /Rename session Persisted shared session/,
      }),
    );
    fireEvent.change(screen.getByRole("textbox", { name: /Session title/i }), {
      target: { value: "Renamed shared session" },
    });
    fireEvent.click(
      screen.getByRole("button", {
        name: /Save session Persisted shared session/,
      }),
    );

    await waitFor(() => {
      expect(mockRenameSharedWorkspaceSession).toHaveBeenCalledWith({
        sourceFlowId: "flow-1",
        sessionId: "persisted-session",
        title: "Renamed shared session",
      });
    });
    expect(
      await screen.findByText("Renamed shared session"),
    ).toBeInTheDocument();
  });

  it("keeps an exact persisted shared session rename after reload", async () => {
    let persistedTitle = "Persisted shared session";

    mockGetSharedWorkspaceSessions.mockImplementation(() =>
      Promise.resolve(
        buildSharedSessionsResponse([
          buildSharedSession("persisted-session", persistedTitle, {
            runId: "run-persisted-1",
            status: "RUNNING",
            isLocalShell: false,
          }),
        ]),
      ),
    );
    mockRenameSharedWorkspaceSession.mockImplementation(
      async ({ title }: { title: string }) => {
        persistedTitle = title;
        return {};
      },
    );

    const { unmount } = render(<AgentWorkspacePage />);

    await findSessionButton("Persisted shared session");
    fireEvent.click(
      screen.getByRole("button", {
        name: /Rename session Persisted shared session/,
      }),
    );
    fireEvent.input(screen.getByTestId("workspace-session-rename-input"), {
      target: { value: "Reload-safe title" },
    });
    fireEvent.click(
      screen.getByRole("button", {
        name: /Save session Persisted shared session/,
      }),
    );

    await waitFor(() => {
      expect(mockRenameSharedWorkspaceSession).toHaveBeenCalledWith({
        sourceFlowId: "flow-1",
        sessionId: "persisted-session",
        title: "Reload-safe title",
      });
    });
    expect(await findSessionButton("Reload-safe title")).toBeInTheDocument();

    unmount();
    render(<AgentWorkspacePage />);

    expect(await findSessionButton("Reload-safe title")).toBeInTheDocument();
    expect(querySessionButton("Persisted shared session")).toBeUndefined();
    expect(
      querySessionButton("Persisted shared sessionReload-safe title"),
    ).toBeUndefined();
    expect(
      querySessionButton("Persisted shared session Reload-safe title"),
    ).toBeUndefined();
  });

  it("rolls back a failed persisted shared session rename", async () => {
    mockRenameSharedWorkspaceSession.mockRejectedValueOnce(
      new Error("Rename failed"),
    );
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          {
            id: "persisted-session",
            title: "Persisted shared session",
            hasMessages: true,
            runId: "run-persisted-1",
            status: "RUNNING",
            agentName: "Revenue agent",
            updatedAt: "2026-01-03T12:00:00Z",
            timeLabel: "2m",
            isDefault: false,
          },
        ],
        nextCursor: null,
      },
    });

    render(<AgentWorkspacePage />);

    await findSessionButton("Persisted shared session");
    fireEvent.click(
      screen.getByRole("button", {
        name: /Rename session Persisted shared session/,
      }),
    );
    fireEvent.change(screen.getByRole("textbox", { name: /Session title/i }), {
      target: { value: "Renamed shared session" },
    });
    fireEvent.click(
      screen.getByRole("button", {
        name: /Save session Persisted shared session/,
      }),
    );

    await waitFor(() => {
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Unable to rename session",
        list: ["Rename failed"],
      });
    });
    await waitFor(() => {
      expect(getSessionButton("Persisted shared session")).toBeInTheDocument();
    });
    expect(querySessionButton("Renamed shared session")).toBeUndefined();
  });

  it("optimistically deletes a persisted shared session and rolls back when the shared API fails", async () => {
    mockDeleteSharedWorkspaceSession.mockRejectedValueOnce(
      new Error("Delete failed"),
    );
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          {
            id: "persisted-session",
            title: "Persisted shared session",
            hasMessages: true,
            runId: "run-persisted-1",
            status: "RUNNING",
            agentName: "Revenue agent",
            updatedAt: "2026-01-03T12:00:00Z",
            timeLabel: "2m",
            isDefault: false,
          },
        ],
        nextCursor: null,
      },
    });

    render(<AgentWorkspacePage />);

    const persistedSession = await findSessionButton(
      "Persisted shared session",
    );
    fireEvent.click(persistedSession);
    expect(persistedSession).toHaveAttribute("aria-current", "true");

    fireEvent.click(
      screen.getByRole("button", {
        name: /Delete session Persisted shared session/,
      }),
    );

    await waitFor(() => {
      expect(querySessionButton("Persisted shared session")).toBeUndefined();
    });
    expect(mockDeleteSharedWorkspaceSession).toHaveBeenCalledWith({
      sourceFlowId: "flow-1",
      sessionId: "persisted-session",
    });

    await waitFor(() => {
      expect(mockSetErrorData).toHaveBeenCalledWith({
        title: "Unable to delete session",
        list: ["Delete failed"],
      });
    });
    await waitFor(() => {
      expect(getSessionButton("Persisted shared session")).toHaveAttribute(
        "aria-current",
        "true",
      );
    });
  });

  it("clears persisted Default Session data through the shared API while preserving the default row", async () => {
    mockGetSharedWorkspaceSessions.mockResolvedValue({
      data: {
        items: [
          {
            id: "default-session",
            title: "Default Session",
            hasMessages: true,
            runId: "run-default-1",
            status: "RUNNING",
            agentName: "Public Flow",
            updatedAt: "2026-01-03T12:00:00Z",
            timeLabel: "2m",
            isDefault: true,
          },
        ],
        nextCursor: null,
      },
    });

    render(<AgentWorkspacePage />);

    const defaultSession = await findSessionButton("Default Session");
    expect(defaultSession).toHaveAttribute("data-run-id", "run-default-1");

    fireEvent.click(
      screen.getByRole("button", { name: /Clear default session/ }),
    );

    await waitFor(() => {
      expect(mockDeleteSharedWorkspaceSession).toHaveBeenCalledWith({
        sourceFlowId: "flow-1",
        sessionId: "default-session",
      });
    });
    expect(getSessionButton("Default Session")).toBeInTheDocument();
    expect(getSessionButton("Default Session")).not.toHaveAttribute(
      "data-run-id",
    );
  });

  it("shows invalid workspace for a PRIVATE flow instead of using owner/private workspace mode", async () => {
    mockGetFlow.mockResolvedValue({ ...publicFlow, access_type: "PRIVATE" });

    render(<AgentWorkspacePage />);

    expect(
      await screen.findByTestId("invalid-workspace-main"),
    ).toHaveTextContent("Workspace not found");
    expect(screen.getByTestId("invalid-workspace-sidebar")).toHaveTextContent(
      "Workspace not found",
    );
    expect(mockNavigate).not.toHaveBeenCalledWith("/");
    expect(mockNavigate).not.toHaveBeenCalledWith("/flows");
    expect(mockUsePostCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
    expect(mockCreateOwnerPrivateWorkspaceRun).not.toHaveBeenCalled();
  });

  it("shows invalid workspace when flow has no inputs and outputs", async () => {
    mockGetFlow.mockResolvedValue({ ...publicFlow, data: { nodes: [] } });
    mockGetInputsAndOutputs.mockReturnValue({ inputs: [], outputs: [] });

    render(<AgentWorkspacePage />);

    expect(
      await screen.findByTestId("invalid-workspace-main"),
    ).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalledWith("/");
    expect(mockNavigate).not.toHaveBeenCalledWith("/flows");
  });

  it("shows invalid workspace when the public flow is missing an input node", async () => {
    mockGetInputsAndOutputs.mockReturnValue({
      inputs: [],
      outputs: [{ id: "out-1" }],
    });

    render(<AgentWorkspacePage />);

    expect(
      await screen.findByTestId("invalid-workspace-main"),
    ).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalledWith("/");
    expect(mockNavigate).not.toHaveBeenCalledWith("/flows");
  });

  it("shows invalid workspace when the public flow is missing an output node", async () => {
    mockGetInputsAndOutputs.mockReturnValue({
      inputs: [{ id: "in-1" }],
      outputs: [],
    });

    render(<AgentWorkspacePage />);

    expect(
      await screen.findByTestId("invalid-workspace-main"),
    ).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalledWith("/");
    expect(mockNavigate).not.toHaveBeenCalledWith("/flows");
  });

  it("keeps the initialization loading state until the public flow request resolves", async () => {
    const deferredFlow = createDeferred<typeof publicFlow>();
    mockGetFlow.mockReturnValue(deferredFlow.promise);

    render(<AgentWorkspacePage />);

    expect(screen.getByText("Loading workspace...")).toBeInTheDocument();
    expect(mockNavigate).not.toHaveBeenCalled();

    await act(async () => {
      deferredFlow.resolve(publicFlow);
    });

    await waitFor(() => {
      expect(
        screen.queryByText("Loading workspace..."),
      ).not.toBeInTheDocument();
    });
    expect(mockNavigate).not.toHaveBeenCalled();
  });

  it("treats public_flow 404 as an expected invalid workspace without crashing or redirecting", async () => {
    mockGetFlow.mockRejectedValue({
      response: { status: 404 },
      message: "public_flow not found",
    });

    render(<AgentWorkspacePage />);

    expect(
      await screen.findByTestId("invalid-workspace-main"),
    ).toHaveTextContent("This public workspace was not found");
    expect(screen.getByTestId("invalid-workspace-sidebar")).toHaveTextContent(
      "Workspace not found",
    );
    expect(mockNavigate).not.toHaveBeenCalledWith("/");
    expect(mockNavigate).not.toHaveBeenCalledWith("/flows");
  });

  it("creates client_id cookie when missing", async () => {
    mockGetCookie.mockReturnValue(undefined);

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(mockSetCookie).toHaveBeenCalledWith(
        "client_id",
        "generated-client-id",
        expect.objectContaining({ sameSite: "strict" }),
      );
      expect(mockSetClientId).toHaveBeenCalledWith("generated-client-id");
    });
  });
});
