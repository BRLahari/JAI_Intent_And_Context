import type { AxiosError } from "axios";
import { api } from "@/controllers/API/api";
import useAuthStore from "@/stores/authStore";
import {
  addGroupMember,
  assignGroupWorkflow,
  canAccessGroupPageFromState,
  createGroup,
  createReceivedWorkflowMarkerMap,
  deleteGroup,
  deleteGroupMember,
  distributeGroupWorkflow,
  getGroup,
  getGroupAudit,
  getGroupDistribution,
  getGroupDistributions,
  getGroupMembers,
  getGroupPageCapabilities,
  getGroupPermissions,
  getGroups,
  getGroupWorkflow,
  getGroupWorkflowHistory,
  getGroupWorkflowLogs,
  getGroupWorkflowMessages,
  getGroupWorkflowProject,
  getGroupWorkflows,
  getRbacAudit,
  getReceivedWorkflows,
  groupHasManageableRole,
  RBAC_QUERY_KEYS,
  searchGroupUsers,
  unassignGroupWorkflow,
  updateGroup,
  updateGroupMemberRole,
  updateGroupPermissions,
  useAddGroupMember,
  useAssignGroupWorkflow,
  useCanAccessGroupPage,
  useCreateGroup,
  useDeleteGroupMember,
  useDistributeGroupWorkflow,
  useGetGroupAudit,
  useGetGroupDistributions,
  useGetGroupPageCapabilities,
  useGetGroupWorkflow,
  useGetGroupWorkflowHistory,
  useGetGroupWorkflowLogs,
  useGetGroupWorkflowMessages,
  useGetGroupWorkflowProject,
  useGetGroupWorkflows,
  useUnassignGroupWorkflow,
  useUpdateGroupMemberRole,
  useUpdateGroupPermissions,
} from "../index";

jest.mock("@/controllers/API/api", () => ({
  api: {
    get: jest.fn(),
    post: jest.fn(),
    patch: jest.fn(),
    put: jest.fn(),
    delete: jest.fn(),
  },
}));

jest.mock("@/controllers/API/helpers/constants", () => ({
  getURL: (key: string) =>
    key === "GROUPS" ? "/api/v1/groups" : `/api/v1/${key.toLowerCase()}`,
}));

const invalidateQueries = jest.fn();
const removeQueries = jest.fn();
const query = jest.fn();
const mutate = jest.fn();

jest.mock("@/controllers/API/services/request-processor", () => ({
  UseRequestProcessor: () => ({
    query,
    mutate,
    queryClient: { invalidateQueries, removeQueries },
  }),
}));

jest.mock("@/stores/authStore", () => jest.fn());

const mockedApi = api as jest.Mocked<typeof api>;
const mockedUseAuthStore = useAuthStore as unknown as jest.Mock;

describe("RBAC frontend API clients", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockedApi.get.mockResolvedValue({ data: [] });
    mockedApi.post.mockResolvedValue({ data: { id: "created" } });
    mockedApi.patch.mockResolvedValue({ data: { id: "updated" } });
    mockedApi.put.mockResolvedValue({ data: [] });
    mockedApi.delete.mockResolvedValue({ data: undefined });
  });

  it.each([
    ["getGroups", () => getGroups(), "get", "/api/v1/groups", undefined],
    [
      "getGroupPageCapabilities",
      () => getGroupPageCapabilities(),
      "get",
      "/api/v1/groups/capabilities",
      undefined,
    ],
    [
      "createGroup",
      () =>
        createGroup({
          name: "Team",
          owner_user_ids: ["owner-1"],
          permission_template: ["Workflow:Read"],
        }),
      "post",
      "/api/v1/groups",
      {
        name: "Team",
        owner_user_ids: ["owner-1"],
        permission_template: ["Workflow:Read"],
      },
    ],
    [
      "getGroup",
      () => getGroup("group-1"),
      "get",
      "/api/v1/groups/group-1",
      undefined,
    ],
    [
      "updateGroup",
      () => updateGroup("group-1", { name: "New" }),
      "patch",
      "/api/v1/groups/group-1",
      { name: "New" },
    ],
    [
      "deleteGroup",
      () => deleteGroup("group-1"),
      "delete",
      "/api/v1/groups/group-1",
      undefined,
    ],
    [
      "getGroupMembers",
      () => getGroupMembers("group-1"),
      "get",
      "/api/v1/groups/group-1/members",
      undefined,
    ],
    [
      "addGroupMember",
      () => addGroupMember("group-1", { user_id: "user-1", role: "ADMIN" }),
      "post",
      "/api/v1/groups/group-1/members",
      { user_id: "user-1", role: "ADMIN" },
    ],
    [
      "updateGroupMemberRole",
      () => updateGroupMemberRole("group-1", "user-1", { role: "OWNER" }),
      "patch",
      "/api/v1/groups/group-1/members/user-1/role",
      { role: "OWNER" },
    ],
    [
      "deleteGroupMember",
      () => deleteGroupMember("group-1", "user-1"),
      "delete",
      "/api/v1/groups/group-1/members/user-1",
      undefined,
    ],
    [
      "searchGroupUsers",
      () => searchGroupUsers({ username: "jane doe", limit: 5 }),
      "get",
      "/api/v1/groups/users/search?username=jane+doe&limit=5",
      undefined,
    ],
    [
      "getGroupPermissions",
      () => getGroupPermissions("group-1"),
      "get",
      "/api/v1/groups/group-1/permissions",
      undefined,
    ],
    [
      "updateGroupPermissions",
      () =>
        updateGroupPermissions("group-1", {
          permissions: [
            { object_type: "workflow", action: "read", is_enabled: true },
          ],
        }),
      "put",
      "/api/v1/groups/group-1/permissions",
      {
        permissions: [
          { object_type: "workflow", action: "read", is_enabled: true },
        ],
      },
    ],
    [
      "getGroupWorkflows",
      () => getGroupWorkflows("group-1"),
      "get",
      "/api/v1/groups/group-1/workflows",
      undefined,
    ],
    [
      "assignGroupWorkflow",
      () => assignGroupWorkflow("group-1", "flow-1"),
      "post",
      "/api/v1/groups/group-1/workflows/flow-1/assign",
      undefined,
    ],
    [
      "unassignGroupWorkflow",
      () => unassignGroupWorkflow("group-1", "flow-1"),
      "delete",
      "/api/v1/groups/group-1/workflows/flow-1/assign",
      undefined,
    ],
    [
      "getGroupWorkflow",
      () => getGroupWorkflow("group-1", "flow-1"),
      "get",
      "/api/v1/groups/group-1/workflows/flow-1",
      undefined,
    ],
    [
      "getGroupWorkflowMessages",
      () => getGroupWorkflowMessages("group-1", "flow-1"),
      "get",
      "/api/v1/groups/group-1/workflows/flow-1/messages",
      undefined,
    ],
    [
      "getGroupWorkflowLogs",
      () => getGroupWorkflowLogs("group-1", "flow-1"),
      "get",
      "/api/v1/groups/group-1/workflows/flow-1/logs",
      undefined,
    ],
    [
      "getGroupWorkflowHistory",
      () => getGroupWorkflowHistory("group-1", "flow-1"),
      "get",
      "/api/v1/groups/group-1/workflows/flow-1/history",
      undefined,
    ],
    [
      "getGroupWorkflowProject",
      () => getGroupWorkflowProject("group-1", "flow-1"),
      "get",
      "/api/v1/groups/group-1/workflows/flow-1/project",
      undefined,
    ],
    [
      "distributeGroupWorkflow",
      () =>
        distributeGroupWorkflow("group-1", "flow-1", {
          target_user_ids: ["user-1"],
          mode: "copy",
          note: null,
          all_active_members: true,
          sanitize_secrets: false,
          auto_assign_source_to_group: true,
        }),
      "post",
      "/api/v1/groups/group-1/workflows/flow-1/distribute",
      {
        target_user_ids: ["user-1"],
        mode: "copy",
        note: null,
        all_active_members: true,
        sanitize_secrets: false,
        auto_assign_source_to_group: true,
      },
    ],
    [
      "getGroupDistributions",
      () => getGroupDistributions("group-1"),
      "get",
      "/api/v1/groups/group-1/distributions",
      undefined,
    ],
    [
      "getGroupDistribution",
      () => getGroupDistribution("group-1", "dist-1"),
      "get",
      "/api/v1/groups/group-1/distributions/dist-1",
      undefined,
    ],
    [
      "getReceivedWorkflows",
      () => getReceivedWorkflows(),
      "get",
      "/api/v1/groups/received-workflows",
      undefined,
    ],
    [
      "getGroupAudit",
      () => getGroupAudit("group-1", { limit: 10, offset: 20 }),
      "get",
      "/api/v1/groups/group-1/audit?limit=10&offset=20",
      undefined,
    ],
    [
      "getRbacAudit",
      () => getRbacAudit({ action: "group.create" }),
      "get",
      "/api/v1/groups/audit?action=group.create",
      undefined,
    ],
  ])(
    "%s calls the expected endpoint",
    async (_name, callClient, method, url, payload) => {
      await callClient();

      if (payload === undefined) {
        expect(mockedApi[method]).toHaveBeenCalledWith(url);
      } else {
        expect(mockedApi[method]).toHaveBeenCalledWith(url, payload);
      }
    },
  );
});

describe("RBAC frontend API helpers", () => {
  it("transforms received workflow markers into a map keyed by target flow id or workflow id", () => {
    expect(
      createReceivedWorkflowMarkerMap([
        {
          id: "marker-1",
          target_flow_id: "target-flow-1",
          workflow_id: "workflow-1",
        },
        { id: "marker-2", target_flow_id: null, workflow_id: "workflow-2" },
      ]),
    ).toEqual({
      "target-flow-1": {
        id: "marker-1",
        target_flow_id: "target-flow-1",
        workflow_id: "workflow-1",
      },
      "workflow-2": {
        id: "marker-2",
        target_flow_id: null,
        workflow_id: "workflow-2",
      },
    });
  });

  it.each([
    ["OWNER", true],
    ["ADMIN", true],
    ["USER", false],
  ])("treats %s group membership manageability as %s", (role, expected) => {
    expect(
      groupHasManageableRole({
        id: "group-1",
        name: "Group",
        current_user_role: role,
      }),
    ).toBe(expected);
  });

  it("computes capability access for superuser, manageable memberships, user-only memberships, no groups, 403, and unauthenticated state", () => {
    const forbiddenError = { response: { status: 403 } } as AxiosError;

    expect(
      canAccessGroupPageFromState({
        isAuthenticated: true,
        isSuperuser: true,
        groups: [],
      }),
    ).toBe(true);
    expect(
      canAccessGroupPageFromState({
        isAuthenticated: true,
        isSuperuser: false,
        groups: [{ id: "1", name: "Owner", current_user_role: "OWNER" }],
      }),
    ).toBe(true);
    expect(
      canAccessGroupPageFromState({
        isAuthenticated: true,
        isSuperuser: false,
        groups: [
          { id: "1", name: "Admin", role: { id: "role-1", name: "ADMIN" } },
        ],
      }),
    ).toBe(true);
    expect(
      canAccessGroupPageFromState({
        isAuthenticated: true,
        isSuperuser: false,
        groups: [{ id: "1", name: "User", current_user_role: "USER" }],
      }),
    ).toBe(false);
    expect(
      canAccessGroupPageFromState({
        isAuthenticated: true,
        isSuperuser: false,
        groups: [],
      }),
    ).toBe(false);
    expect(
      canAccessGroupPageFromState({
        isAuthenticated: true,
        isSuperuser: false,
        error: forbiddenError,
      }),
    ).toBe(false);
    expect(
      canAccessGroupPageFromState({
        isAuthenticated: false,
        isSuperuser: true,
        groups: [{ id: "1", name: "Owner", current_user_role: "OWNER" }],
      }),
    ).toBe(false);
  });
});

describe("RBAC frontend hooks", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockedUseAuthStore.mockImplementation((selector) =>
      selector({
        isAuthenticated: true,
        isAdmin: false,
        userData: { is_superuser: false },
      }),
    );
    query.mockReturnValue({ data: undefined });
    mutate.mockImplementation((_key, _fn, options) => ({ options }));
  });

  it("create group invalidates group list and group-page capability keys", () => {
    const mutation = useCreateGroup() as unknown as {
      options: { onSettled: () => void };
    };

    mutation.options.onSettled();

    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.groups,
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.canAccessGroupPage,
    });
  });

  it.each([
    ["add", () => useAddGroupMember({ groupId: "group-1" })],
    [
      "update role",
      () => useUpdateGroupMemberRole({ groupId: "group-1", userId: "user-1" }),
    ],
    [
      "delete",
      () => useDeleteGroupMember({ groupId: "group-1", userId: "user-1" }),
    ],
  ])(
    "%s member mutation invalidates members, group list, and group detail",
    (_name, callHook) => {
      const mutation = callHook() as unknown as {
        options: { onSettled: () => void };
      };

      mutation.options.onSettled();

      expect(invalidateQueries).toHaveBeenCalledWith({
        queryKey: RBAC_QUERY_KEYS.members("group-1"),
      });
      expect(invalidateQueries).toHaveBeenCalledWith({
        queryKey: RBAC_QUERY_KEYS.groups,
      });
      expect(invalidateQueries).toHaveBeenCalledWith({
        queryKey: RBAC_QUERY_KEYS.group("group-1"),
      });
      expect(invalidateQueries).toHaveBeenCalledWith({
        queryKey: RBAC_QUERY_KEYS.canAccessGroupPage,
      });
    },
  );

  it.each([
    [
      "assign",
      () => useAssignGroupWorkflow({ groupId: "group-1", flowId: "flow-1" }),
    ],
    [
      "unassign",
      () => useUnassignGroupWorkflow({ groupId: "group-1", flowId: "flow-1" }),
    ],
  ])(
    "%s workflow mutation invalidates group workflows, workflow detail, and group detail",
    (_name, callHook) => {
      const mutation = callHook() as unknown as {
        options: { onSettled: () => void };
      };

      mutation.options.onSettled();

      expect(invalidateQueries).toHaveBeenCalledWith({
        queryKey: RBAC_QUERY_KEYS.workflows("group-1"),
      });
      expect(invalidateQueries).toHaveBeenCalledWith({
        queryKey: RBAC_QUERY_KEYS.workflow("group-1", "flow-1"),
      });
      expect(invalidateQueries).toHaveBeenCalledWith({
        queryKey: RBAC_QUERY_KEYS.groups,
      });
      expect(invalidateQueries).toHaveBeenCalledWith({
        queryKey: RBAC_QUERY_KEYS.group("group-1"),
      });
    },
  );

  it("permission mutation invalidates group permissions", () => {
    const mutation = useUpdateGroupPermissions({
      groupId: "group-1",
    }) as unknown as { options: { onSettled: () => void } };

    mutation.options.onSettled();

    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.permissions("group-1"),
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.groups,
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.group("group-1"),
    });
  });

  it("distribution mutation invalidates distributions and received workflow markers", () => {
    const mutation = useDistributeGroupWorkflow({
      groupId: "group-1",
      flowId: "flow-1",
    }) as unknown as { options: { onSettled: () => void } };

    mutation.options.onSettled(undefined, undefined, {
      target_user_ids: ["user-1"],
      mode: "copy",
      note: null,
      all_active_members: true,
      sanitize_secrets: false,
      auto_assign_source_to_group: true,
    });

    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.distributions("group-1"),
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.receivedWorkflows,
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.workflows("group-1"),
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.workflow("group-1", "flow-1"),
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.groups,
    });
    expect(invalidateQueries).toHaveBeenCalledWith({
      queryKey: RBAC_QUERY_KEYS.group("group-1"),
    });
  });

  it.each([
    ["superuser", true, true],
    ["OWNER", true, true],
    ["ADMIN", true, true],
    ["USER", true, false],
    ["no groups", true, false],
    ["unauthenticated", false, false],
  ])(
    "capability hook resolves %s access to %s from the capability endpoint",
    async (_case, isAuthenticated, expected) => {
      mockedUseAuthStore.mockImplementation((selector) =>
        selector({
          isAuthenticated,
          isAdmin: false,
          userData: { is_superuser: false },
        }),
      );
      mockedApi.get.mockResolvedValue({
        data: {
          can_access_group_page: expected,
          is_superuser: _case === "superuser",
          managed_group_count: expected ? 1 : 0,
          roles: expected ? ["OWNER"] : [],
        },
      });

      useCanAccessGroupPage();
      const queryFn = query.mock.calls[0][1];

      await expect(queryFn()).resolves.toBe(expected);
      if (isAuthenticated) {
        expect(mockedApi.get).toHaveBeenCalledWith(
          "/api/v1/groups/capabilities",
        );
      } else {
        expect(mockedApi.get).not.toHaveBeenCalled();
      }
      expect(query.mock.calls[0][2]).toMatchObject({
        retry: false,
        throwOnError: false,
      });
    },
  );

  it("capability hook converts 403 responses to false without surfacing a query error", async () => {
    mockedApi.get.mockRejectedValue({ response: { status: 403 } });

    useCanAccessGroupPage();
    const queryFn = query.mock.calls[0][1];

    await expect(queryFn()).resolves.toBe(false);
    expect(query.mock.calls[0][2]).toMatchObject({
      retry: false,
      throwOnError: false,
    });
  });

  it("workflow read hook keeps protected query defaults and does not retry a 403", async () => {
    const forbiddenError = {
      response: {
        status: 403,
        data: { detail: "You do not have permission to read workflows." },
      },
    };
    mockedApi.get.mockRejectedValue(forbiddenError);

    useGetGroupWorkflows({ groupId: "group-1" }, { retry: true });

    expect(query.mock.calls[0][0]).toEqual(
      RBAC_QUERY_KEYS.workflows("group-1"),
    );
    expect(query.mock.calls[0][2]).toMatchObject({
      enabled: true,
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    });

    const queryFn = query.mock.calls[0][1];
    await expect(queryFn()).rejects.toBe(forbiddenError);
    expect(mockedApi.get).toHaveBeenCalledTimes(1);
    expect(mockedApi.get).toHaveBeenCalledWith(
      "/api/v1/groups/group-1/workflows",
    );
  });

  it.each([
    [
      "useGetGroupWorkflow",
      () => useGetGroupWorkflow({ groupId: "group-1", flowId: "flow-1" }),
    ],
    [
      "useGetGroupWorkflowMessages",
      () =>
        useGetGroupWorkflowMessages({ groupId: "group-1", flowId: "flow-1" }),
    ],
    [
      "useGetGroupWorkflowLogs",
      () => useGetGroupWorkflowLogs({ groupId: "group-1", flowId: "flow-1" }),
    ],
    [
      "useGetGroupWorkflowHistory",
      () =>
        useGetGroupWorkflowHistory({ groupId: "group-1", flowId: "flow-1" }),
    ],
    [
      "useGetGroupWorkflowProject",
      () =>
        useGetGroupWorkflowProject({ groupId: "group-1", flowId: "flow-1" }),
    ],
    [
      "useGetGroupDistributions",
      () => useGetGroupDistributions({ groupId: "group-1" }),
    ],
    ["useGetGroupAudit", () => useGetGroupAudit({ groupId: "group-1" })],
  ])("%s applies protected no-retry query defaults", (_name, callHook) => {
    callHook();

    expect(query.mock.calls[0][2]).toMatchObject({
      enabled: true,
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    });
  });

  it("group-page capability query is disabled until authenticated", () => {
    mockedUseAuthStore.mockImplementation((selector) =>
      selector({
        isAuthenticated: false,
        isAdmin: false,
        userData: { is_superuser: false },
      }),
    );

    useGetGroupPageCapabilities();

    expect(query.mock.calls[0][0]).toEqual(
      RBAC_QUERY_KEYS.groupPageCapabilities,
    );
    expect(query.mock.calls[0][2]).toMatchObject({ enabled: false });
  });
});
