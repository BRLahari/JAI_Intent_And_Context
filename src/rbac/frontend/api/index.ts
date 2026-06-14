import { api } from "@/controllers/API/api";
import { getURL } from "@/controllers/API/helpers/constants";
import { UseRequestProcessor } from "@/controllers/API/services/request-processor";
import useAuthStore from "@/stores/authStore";
import type {
  AddGroupMemberRequest,
  AuditLogItem,
  AuditPaginationRequest,
  AuditPaginationResponse,
  CreateGroupRequest,
  Distribution,
  DistributionListResponse,
  Group,
  GroupPageCapability,
  GroupMember,
  GroupPermission,
  GroupPermissionsResponse,
  GroupWorkflowDetail,
  GroupWorkflowListResponse,
  ReceivedWorkflowLookupResponse,
  ReceivedWorkflowMarker,
  Role,
  UpdateGroupMemberRoleRequest,
  UpdateGroupPermissionsRequest,
  UpdateGroupRequest,
  UserSearchRequest,
  UserSearchResponse,
  WorkflowDistributionRequest,
  WorkflowGroupAssignment,
} from "../types";

type QueryOptions<TData = unknown> = Record<string, unknown> & {
  enabled?: boolean;
  onSettled?: (...args: unknown[]) => void;
  onSuccess?: (data: TData) => void;
};
type MutationOptions<TData = unknown, TVariables = unknown> = Record<
  string,
  unknown
> & {
  onSettled?: (
    data?: TData,
    error?: unknown,
    variables?: TVariables | void,
    context?: unknown,
  ) => void;
};
type QueryResult<_TData = unknown> = unknown;
type MutationResult<_TData = unknown, _TVariables = unknown> = unknown;
type HttpStatusError = { response?: { status?: number } };

export const RBAC_QUERY_KEYS = {
  groups: ["rbac", "groups"] as const,
  group: (groupId: string) => ["rbac", "groups", groupId] as const,
  members: (groupId: string) => ["rbac", "groups", groupId, "members"] as const,
  usersSearch: (username: string) =>
    ["rbac", "groups", "users", "search", username] as const,
  permissions: (groupId: string) =>
    ["rbac", "groups", groupId, "permissions"] as const,
  workflows: (groupId: string) =>
    ["rbac", "groups", groupId, "workflows"] as const,
  workflow: (groupId: string, flowId: string) =>
    ["rbac", "groups", groupId, "workflows", flowId] as const,
  workflowMessages: (groupId: string, flowId: string) =>
    [...RBAC_QUERY_KEYS.workflow(groupId, flowId), "messages"] as const,
  workflowLogs: (groupId: string, flowId: string) =>
    [...RBAC_QUERY_KEYS.workflow(groupId, flowId), "logs"] as const,
  workflowHistory: (groupId: string, flowId: string) =>
    [...RBAC_QUERY_KEYS.workflow(groupId, flowId), "history"] as const,
  workflowProject: (groupId: string, flowId: string) =>
    [...RBAC_QUERY_KEYS.workflow(groupId, flowId), "project"] as const,
  distributions: (groupId: string) =>
    ["rbac", "groups", groupId, "distributions"] as const,
  distribution: (groupId: string, distributionId: string) =>
    ["rbac", "groups", groupId, "distributions", distributionId] as const,
  receivedWorkflows: ["rbac", "groups", "received-workflows"] as const,
  groupAudit: (groupId: string, params?: AuditPaginationRequest) =>
    ["rbac", "groups", groupId, "audit", params] as const,
  audit: (params?: AuditPaginationRequest) =>
    ["rbac", "groups", "audit", params] as const,
  canAccessGroupPage: ["rbac", "groups", "can-access-page"] as const,
  groupPageCapabilities: ["rbac", "groups", "capabilities"] as const,
};

const groupsURL = () => getURL("GROUPS");
const groupURL = (groupId: string) => `${groupsURL()}/${groupId}`;
const workflowURL = (groupId: string, flowId: string) =>
  `${groupURL(groupId)}/workflows/${flowId}`;

const withQueryParams = (url: string, params: object) => {
  const searchParams = new URLSearchParams();
  for (const [key, value] of Object.entries(params) as Array<
    [string, unknown]
  >) {
    if (value !== undefined && value !== null && value !== "") {
      searchParams.set(key, String(value));
    }
  }
  const queryString = searchParams.toString();
  return queryString ? `${url}?${queryString}` : url;
};

export const getGroups = async (): Promise<Group[]> => {
  const response = await api.get<Group[]>(groupsURL());
  return response.data;
};

export const getGroupPageCapabilities =
  async (): Promise<GroupPageCapability> => {
    const response = await api.get<GroupPageCapability>(
      `${groupsURL()}/capabilities`,
    );
    return response.data;
  };

export const createGroup = async (
  payload: CreateGroupRequest,
): Promise<Group> => {
  const response = await api.post<Group>(groupsURL(), payload);
  return response.data;
};

export const getGroup = async (groupId: string): Promise<Group> => {
  const response = await api.get<Group>(groupURL(groupId));
  return response.data;
};

export const updateGroup = async (
  groupId: string,
  payload: UpdateGroupRequest,
): Promise<Group> => {
  const response = await api.patch<Group>(groupURL(groupId), payload);
  return response.data;
};

export const deleteGroup = async (groupId: string): Promise<void> => {
  const response = await api.delete<void>(groupURL(groupId));
  return response.data;
};

export const getGroupMembers = async (
  groupId: string,
): Promise<GroupMember[]> => {
  const response = await api.get<GroupMember[]>(`${groupURL(groupId)}/members`);
  return response.data;
};

export const addGroupMember = async (
  groupId: string,
  payload: AddGroupMemberRequest,
): Promise<GroupMember> => {
  const response = await api.post<GroupMember>(
    `${groupURL(groupId)}/members`,
    payload,
  );
  return response.data;
};

export const updateGroupMemberRole = async (
  groupId: string,
  userId: string,
  payload: UpdateGroupMemberRoleRequest,
): Promise<GroupMember> => {
  const response = await api.patch<GroupMember>(
    `${groupURL(groupId)}/members/${userId}/role`,
    payload,
  );
  return response.data;
};

export const deleteGroupMember = async (
  groupId: string,
  userId: string,
): Promise<void> => {
  const response = await api.delete<void>(
    `${groupURL(groupId)}/members/${userId}`,
  );
  return response.data;
};

export const searchGroupUsers = async ({
  username,
  limit,
}: UserSearchRequest): Promise<UserSearchResponse> => {
  const response = await api.get<UserSearchResponse>(
    withQueryParams(`${groupsURL()}/users/search`, { username, limit }),
  );
  return response.data;
};

export const getGroupPermissions = async (
  groupId: string,
): Promise<GroupPermission[]> => {
  const response = await api.get<GroupPermission[]>(
    `${groupURL(groupId)}/permissions`,
  );
  return response.data;
};

export const updateGroupPermissions = async (
  groupId: string,
  payload: UpdateGroupPermissionsRequest,
): Promise<GroupPermission[]> => {
  const response = await api.put<GroupPermission[]>(
    `${groupURL(groupId)}/permissions`,
    payload,
  );
  return response.data;
};

export const getGroupWorkflows = async (
  groupId: string,
): Promise<GroupWorkflowListResponse> => {
  const response = await api.get<GroupWorkflowListResponse>(
    `${groupURL(groupId)}/workflows`,
  );
  return response.data;
};

export const assignGroupWorkflow = async (
  groupId: string,
  flowId: string,
): Promise<WorkflowGroupAssignment> => {
  const response = await api.post<WorkflowGroupAssignment>(
    `${workflowURL(groupId, flowId)}/assign`,
  );
  return response.data;
};

export const unassignGroupWorkflow = async (
  groupId: string,
  flowId: string,
): Promise<void> => {
  const response = await api.delete<void>(
    `${workflowURL(groupId, flowId)}/assign`,
  );
  return response.data;
};

export const getGroupWorkflow = async (
  groupId: string,
  flowId: string,
): Promise<GroupWorkflowDetail> => {
  const response = await api.get<GroupWorkflowDetail>(
    workflowURL(groupId, flowId),
  );
  return response.data;
};

export const getGroupWorkflowMessages = async (
  groupId: string,
  flowId: string,
): Promise<unknown> => {
  const response = await api.get<unknown>(
    `${workflowURL(groupId, flowId)}/messages`,
  );
  return response.data;
};

export const getGroupWorkflowLogs = async (
  groupId: string,
  flowId: string,
): Promise<unknown> => {
  const response = await api.get<unknown>(
    `${workflowURL(groupId, flowId)}/logs`,
  );
  return response.data;
};

export const getGroupWorkflowHistory = async (
  groupId: string,
  flowId: string,
): Promise<unknown> => {
  const response = await api.get<unknown>(
    `${workflowURL(groupId, flowId)}/history`,
  );
  return response.data;
};

export const getGroupWorkflowProject = async (
  groupId: string,
  flowId: string,
): Promise<unknown> => {
  const response = await api.get<unknown>(
    `${workflowURL(groupId, flowId)}/project`,
  );
  return response.data;
};

export const distributeGroupWorkflow = async (
  groupId: string,
  flowId: string,
  payload: WorkflowDistributionRequest,
): Promise<Distribution> => {
  const response = await api.post<Distribution>(
    `${workflowURL(groupId, flowId)}/distribute`,
    payload,
  );
  return response.data;
};

export const getGroupDistributions = async (
  groupId: string,
): Promise<DistributionListResponse> => {
  const response = await api.get<DistributionListResponse>(
    `${groupURL(groupId)}/distributions`,
  );
  return response.data;
};

export const getGroupDistribution = async (
  groupId: string,
  distributionId: string,
): Promise<Distribution> => {
  const response = await api.get<Distribution>(
    `${groupURL(groupId)}/distributions/${distributionId}`,
  );
  return response.data;
};

export const getReceivedWorkflows =
  async (): Promise<ReceivedWorkflowLookupResponse> => {
    const response = await api.get<ReceivedWorkflowLookupResponse>(
      `${groupsURL()}/received-workflows`,
    );
    return response.data;
  };

export const getGroupAudit = async (
  groupId: string,
  params: AuditPaginationRequest = {},
): Promise<AuditPaginationResponse> => {
  const response = await api.get<AuditPaginationResponse>(
    withQueryParams(`${groupURL(groupId)}/audit`, params),
  );
  return response.data;
};

export const getRbacAudit = async (
  params: AuditPaginationRequest = {},
): Promise<AuditPaginationResponse> => {
  const response = await api.get<AuditPaginationResponse>(
    withQueryParams(`${groupsURL()}/audit`, params),
  );
  return response.data;
};

export const createReceivedWorkflowMarkerMap = (
  markers: ReceivedWorkflowLookupResponse,
): Record<string, ReceivedWorkflowMarker> => {
  return markers.reduce<Record<string, ReceivedWorkflowMarker>>(
    (accumulator, marker) => {
      const markerKey =
        marker.target_flow_id ??
        marker.workflow_id ??
        marker.flow_id ??
        marker.source_flow_id;
      if (markerKey) {
        accumulator[markerKey] = marker;
      }
      return accumulator;
    },
    {},
  );
};

const normalizeRoleName = (role: Group["role"]): string | undefined => {
  if (!role) return undefined;
  if (typeof role === "string") return role.toUpperCase();
  return role.name?.toUpperCase();
};

export const groupHasManageableRole = (group: Group): boolean => {
  const roleName = normalizeRoleName(
    group.current_user_role ?? group.membership_role ?? group.role,
  );
  return roleName === "OWNER" || roleName === "ADMIN";
};

export const canAccessGroupPageFromState = ({
  isAuthenticated,
  isSuperuser,
  groups,
  error,
}: {
  isAuthenticated: boolean;
  isSuperuser: boolean;
  groups?: Group[];
  error?: unknown;
}): boolean => {
  if (!isAuthenticated) return false;
  if (isSuperuser) return true;
  if ((error as HttpStatusError | undefined)?.response?.status === 403)
    return false;
  return groups?.some(groupHasManageableRole) ?? false;
};

const invalidateGroups = (
  queryClient: ReturnType<typeof UseRequestProcessor>["queryClient"],
) => {
  queryClient.invalidateQueries({ queryKey: RBAC_QUERY_KEYS.groups });
  queryClient.invalidateQueries({
    queryKey: RBAC_QUERY_KEYS.canAccessGroupPage,
  });
  queryClient.invalidateQueries({
    queryKey: RBAC_QUERY_KEYS.groupPageCapabilities,
  });
};

const invalidateGroupAndList = (
  queryClient: ReturnType<typeof UseRequestProcessor>["queryClient"],
  groupId: string,
) => {
  invalidateGroups(queryClient);
  queryClient.invalidateQueries({
    queryKey: RBAC_QUERY_KEYS.group(groupId),
  });
};

export const useGetGroups = (
  options?: QueryOptions<Group[]>,
): QueryResult<Group[]> => {
  const { query } = UseRequestProcessor();
  return query(RBAC_QUERY_KEYS.groups, getGroups, {
    refetchOnWindowFocus: false,
    ...options,
  });
};

export const useGetGroupPageCapabilities = (
  options?: QueryOptions<GroupPageCapability>,
): QueryResult<GroupPageCapability> => {
  const { query } = UseRequestProcessor();
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);
  return query(
    RBAC_QUERY_KEYS.groupPageCapabilities,
    getGroupPageCapabilities,
    {
      enabled: isAuthenticated && (options?.enabled ?? true),
      refetchOnWindowFocus: false,
      retry: false,
      ...options,
    },
  );
};

export const useCreateGroup: (
  options?: MutationOptions<Group, CreateGroupRequest>,
) => MutationResult<Group, CreateGroupRequest> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(["useCreateGroup"], createGroup, {
    retry: false,
    ...options,
    onSettled: (data, error, variables, context) => {
      invalidateGroups(queryClient);
      options?.onSettled?.(data, error, variables, context);
    },
  }) as MutationResult<Group, CreateGroupRequest>;
};

export const useGetGroup = (
  params: { groupId: string },
  options?: QueryOptions<Group>,
): QueryResult<Group> => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.group(params.groupId),
    () => getGroup(params.groupId),
    {
      enabled: Boolean(params.groupId) && (options?.enabled ?? true),
      ...options,
    },
  );
};

export const useUpdateGroup = (
  params: { groupId: string },
  options?: MutationOptions<Group, UpdateGroupRequest>,
): MutationResult<Group, UpdateGroupRequest> => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(
    ["useUpdateGroup", params.groupId],
    (payload: UpdateGroupRequest) => updateGroup(params.groupId, payload),
    {
      retry: false,
      ...options,
      onSettled: (data, error, variables, context) => {
        invalidateGroupAndList(queryClient, params.groupId);
        options?.onSettled?.(data, error, variables, context);
      },
    },
  ) as MutationResult<Group, UpdateGroupRequest>;
};

export const useDeleteGroup = (
  params: { groupId: string },
  options?: MutationOptions<void, void>,
): MutationResult<void, void> => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(
    ["useDeleteGroup", params.groupId],
    () => deleteGroup(params.groupId),
    {
      retry: false,
      ...options,
      onSettled: (data, error, variables, context) => {
        invalidateGroups(queryClient);
        queryClient.removeQueries({
          queryKey: RBAC_QUERY_KEYS.group(params.groupId),
        });
        options?.onSettled?.(data, error, variables, context);
      },
    },
  ) as MutationResult<void, void>;
};

export const useGetGroupMembers = (
  params: { groupId: string },
  options?: QueryOptions<GroupMember[]>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.members(params.groupId),
    () => getGroupMembers(params.groupId),
    {
      enabled: Boolean(params.groupId) && (options?.enabled ?? true),
      ...options,
    },
  );
};

export const useAddGroupMember = (
  params: { groupId: string },
  options?: MutationOptions<GroupMember, AddGroupMemberRequest>,
) => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(
    ["useAddGroupMember", params.groupId],
    (payload: AddGroupMemberRequest) => addGroupMember(params.groupId, payload),
    {
      retry: false,
      ...options,
      onSettled: (data, error, variables, context) => {
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.members(params.groupId),
        });
        invalidateGroupAndList(queryClient, params.groupId);
        options?.onSettled?.(data, error, variables, context);
      },
    },
  );
};

export const useUpdateGroupMemberRole = (
  params: { groupId: string; userId: string },
  options?: MutationOptions<GroupMember, UpdateGroupMemberRoleRequest>,
) => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(
    ["useUpdateGroupMemberRole", params.groupId, params.userId],
    (payload: UpdateGroupMemberRoleRequest) =>
      updateGroupMemberRole(params.groupId, params.userId, payload),
    {
      retry: false,
      ...options,
      onSettled: (data, error, variables, context) => {
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.members(params.groupId),
        });
        invalidateGroupAndList(queryClient, params.groupId);
        options?.onSettled?.(data, error, variables, context);
      },
    },
  );
};

export const useDeleteGroupMember = (
  params: { groupId: string; userId: string },
  options?: MutationOptions<void, void>,
) => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(
    ["useDeleteGroupMember", params.groupId, params.userId],
    () => deleteGroupMember(params.groupId, params.userId),
    {
      retry: false,
      ...options,
      onSettled: (data, error, variables, context) => {
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.members(params.groupId),
        });
        invalidateGroupAndList(queryClient, params.groupId);
        options?.onSettled?.(data, error, variables, context);
      },
    },
  );
};

export const useSearchGroupUsers = (
  params: UserSearchRequest,
  options?: QueryOptions<UserSearchResponse>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.usersSearch(params.username),
    () => searchGroupUsers(params),
    {
      enabled: Boolean(params.username) && (options?.enabled ?? true),
      ...options,
    },
  );
};

export const useGetGroupPermissions = (
  params: { groupId: string },
  options?: QueryOptions<GroupPermissionsResponse>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.permissions(params.groupId),
    () => getGroupPermissions(params.groupId),
    {
      enabled: Boolean(params.groupId) && (options?.enabled ?? true),
      ...options,
    },
  );
};

export const useUpdateGroupPermissions = (
  params: { groupId: string },
  options?: MutationOptions<GroupPermission[], UpdateGroupPermissionsRequest>,
) => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(
    ["useUpdateGroupPermissions", params.groupId],
    (payload: UpdateGroupPermissionsRequest) =>
      updateGroupPermissions(params.groupId, payload),
    {
      retry: false,
      ...options,
      onSettled: (data, error, variables, context) => {
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.permissions(params.groupId),
        });
        invalidateGroupAndList(queryClient, params.groupId);
        options?.onSettled?.(data, error, variables, context);
      },
    },
  );
};

export const useGetGroupWorkflows = (
  params: { groupId: string },
  options?: QueryOptions<GroupWorkflowListResponse>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.workflows(params.groupId),
    () => getGroupWorkflows(params.groupId),
    {
      ...options,
      enabled: Boolean(params.groupId) && (options?.enabled ?? true),
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
  );
};

export const useAssignGroupWorkflow = (
  params: { groupId: string; flowId: string },
  options?: MutationOptions<WorkflowGroupAssignment, void>,
) => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(
    ["useAssignGroupWorkflow", params.groupId, params.flowId],
    () => assignGroupWorkflow(params.groupId, params.flowId),
    {
      retry: false,
      ...options,
      onSettled: (data, error, variables, context) => {
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.workflows(params.groupId),
        });
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.workflow(params.groupId, params.flowId),
        });
        invalidateGroupAndList(queryClient, params.groupId);
        options?.onSettled?.(data, error, variables, context);
      },
    },
  );
};

export const useUnassignGroupWorkflow = (
  params: { groupId: string; flowId: string },
  options?: MutationOptions<void, void>,
) => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(
    ["useUnassignGroupWorkflow", params.groupId, params.flowId],
    () => unassignGroupWorkflow(params.groupId, params.flowId),
    {
      retry: false,
      ...options,
      onSettled: (data, error, variables, context) => {
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.workflows(params.groupId),
        });
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.workflow(params.groupId, params.flowId),
        });
        invalidateGroupAndList(queryClient, params.groupId);
        queryClient.removeQueries({
          queryKey: RBAC_QUERY_KEYS.workflow(params.groupId, params.flowId),
        });
        options?.onSettled?.(data, error, variables, context);
      },
    },
  );
};

export const useGetGroupWorkflow = (
  params: { groupId: string; flowId: string },
  options?: QueryOptions<GroupWorkflowDetail>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.workflow(params.groupId, params.flowId),
    () => getGroupWorkflow(params.groupId, params.flowId),
    {
      ...options,
      enabled:
        Boolean(params.groupId && params.flowId) && (options?.enabled ?? true),
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
  );
};

export const useGetGroupWorkflowMessages = (
  params: { groupId: string; flowId: string },
  options?: QueryOptions<unknown>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.workflowMessages(params.groupId, params.flowId),
    () => getGroupWorkflowMessages(params.groupId, params.flowId),
    {
      ...options,
      enabled:
        Boolean(params.groupId && params.flowId) && (options?.enabled ?? true),
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
  );
};

export const useGetGroupWorkflowLogs = (
  params: { groupId: string; flowId: string },
  options?: QueryOptions<unknown>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.workflowLogs(params.groupId, params.flowId),
    () => getGroupWorkflowLogs(params.groupId, params.flowId),
    {
      ...options,
      enabled:
        Boolean(params.groupId && params.flowId) && (options?.enabled ?? true),
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
  );
};

export const useGetGroupWorkflowHistory = (
  params: { groupId: string; flowId: string },
  options?: QueryOptions<unknown>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.workflowHistory(params.groupId, params.flowId),
    () => getGroupWorkflowHistory(params.groupId, params.flowId),
    {
      ...options,
      enabled:
        Boolean(params.groupId && params.flowId) && (options?.enabled ?? true),
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
  );
};

export const useGetGroupWorkflowProject = (
  params: { groupId: string; flowId: string },
  options?: QueryOptions<unknown>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.workflowProject(params.groupId, params.flowId),
    () => getGroupWorkflowProject(params.groupId, params.flowId),
    {
      ...options,
      enabled:
        Boolean(params.groupId && params.flowId) && (options?.enabled ?? true),
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
  );
};

export const useDistributeGroupWorkflow = (
  params: { groupId: string; flowId: string },
  options?: MutationOptions<Distribution, WorkflowDistributionRequest>,
) => {
  const { mutate, queryClient } = UseRequestProcessor();
  return mutate(
    ["useDistributeGroupWorkflow", params.groupId, params.flowId],
    (payload: WorkflowDistributionRequest) =>
      distributeGroupWorkflow(params.groupId, params.flowId, payload),
    {
      retry: false,
      ...options,
      onSettled: (data, error, variables, context) => {
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.distributions(params.groupId),
        });
        queryClient.invalidateQueries({
          queryKey: RBAC_QUERY_KEYS.receivedWorkflows,
        });
        if (variables?.auto_assign_source_to_group) {
          queryClient.invalidateQueries({
            queryKey: RBAC_QUERY_KEYS.workflows(params.groupId),
          });
          queryClient.invalidateQueries({
            queryKey: RBAC_QUERY_KEYS.workflow(params.groupId, params.flowId),
          });
          invalidateGroupAndList(queryClient, params.groupId);
        }
        options?.onSettled?.(data, error, variables, context);
      },
    },
  );
};

export const useGetGroupDistributions = (
  params: { groupId: string },
  options?: QueryOptions<DistributionListResponse>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.distributions(params.groupId),
    () => getGroupDistributions(params.groupId),
    {
      ...options,
      enabled: Boolean(params.groupId) && (options?.enabled ?? true),
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
  );
};

export const useGetGroupDistribution = (
  params: { groupId: string; distributionId: string },
  options?: QueryOptions<Distribution>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.distribution(params.groupId, params.distributionId),
    () => getGroupDistribution(params.groupId, params.distributionId),
    options,
  );
};

export const useGetReceivedWorkflows = (
  options?: QueryOptions<ReceivedWorkflowLookupResponse>,
) => {
  const { query } = UseRequestProcessor();
  return query(RBAC_QUERY_KEYS.receivedWorkflows, getReceivedWorkflows, {
    refetchOnWindowFocus: false,
    ...options,
  });
};

export const useGetReceivedWorkflowMarkers = (
  options?: QueryOptions<Record<string, ReceivedWorkflowMarker>>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.receivedWorkflows,
    async () => createReceivedWorkflowMarkerMap(await getReceivedWorkflows()),
    {
      refetchOnWindowFocus: false,
      ...options,
    },
  );
};

export const useGetGroupAudit = (
  params: { groupId: string; pagination?: AuditPaginationRequest },
  options?: QueryOptions<AuditPaginationResponse>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.groupAudit(params.groupId, params.pagination),
    () => getGroupAudit(params.groupId, params.pagination),
    {
      ...options,
      enabled: Boolean(params.groupId) && (options?.enabled ?? true),
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
  );
};

export const useGetRbacAudit = (
  params: AuditPaginationRequest = {},
  options?: QueryOptions<AuditPaginationResponse>,
) => {
  const { query } = UseRequestProcessor();
  return query(
    RBAC_QUERY_KEYS.audit(params),
    () => getRbacAudit(params),
    options,
  );
};

export const useCanAccessGroupPage = (
  options?: QueryOptions<boolean>,
): QueryResult<boolean> => {
  const { query } = UseRequestProcessor();
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);

  return query(
    RBAC_QUERY_KEYS.canAccessGroupPage,
    async () => {
      if (!isAuthenticated) return false;
      try {
        const response = await getGroupPageCapabilities();
        return response.can_access_group_page;
      } catch (error) {
        return canAccessGroupPageFromState({
          isAuthenticated,
          isSuperuser: false,
          error,
        });
      }
    },
    {
      enabled: options?.enabled ?? true,
      refetchOnWindowFocus: false,
      retry: false,
      throwOnError: false,
      ...options,
    },
  );
};

export type {
  AuditLogItem,
  Group,
  GroupPageCapability,
  GroupPermission,
  ReceivedWorkflowMarker,
  Role,
};
