export type RoleName = "OWNER" | "ADMIN" | "USER" | string;

export interface Role {
  id: string;
  name: RoleName;
  description?: string | null;
  is_system?: boolean;
  is_active?: boolean;
  created_at?: string;
  updated_at?: string;
}

export interface Group {
  id: string;
  name: string;
  description?: string | null;
  is_enabled?: boolean;
  created_by?: string;
  created_at?: string;
  updated_by?: string | null;
  updated_at?: string;
  disabled_by?: string | null;
  disabled_at?: string | null;
  role?: Role | RoleName | null;
  current_user_role?: Role | RoleName | null;
  membership_role?: Role | RoleName | null;
  owner_count?: number;
  admin_count?: number;
  member_count?: number;
  workflow_count?: number;
}

export interface GroupPageCapability {
  can_access_group_page: boolean;
  is_superuser: boolean;
  managed_group_count: number;
  roles: string[];
}

export interface GroupMember {
  id: string;
  group_id: string;
  user_id: string;
  username?: string;
  email?: string;
  profile_image?: string | null;
  role: Role | RoleName;
  is_active?: boolean;
  added_by?: string;
  added_at?: string;
  removed_by?: string | null;
  removed_at?: string | null;
  updated_by?: string | null;
  updated_at?: string;
}

export interface GroupPermission {
  id?: string;
  group_id?: string;
  object_type: string;
  action: string;
  is_enabled: boolean;
  created_by?: string;
  created_at?: string;
  updated_by?: string | null;
  updated_at?: string;
}

export interface WorkflowGroupAssignment {
  id: string;
  flow_id: string;
  group_id: string;
  assigned_by: string;
  assigned_at: string;
  is_active: boolean;
  removed_by?: string | null;
  removed_at?: string | null;
}

export interface WorkflowBasicInfo {
  id: string;
  name: string;
  description?: string | null;
  created_at?: string | null;
  updated_at?: string | null;
  icon?: string | null;
  icon_bg_color?: string | null;
  gradient?: string | null;
  endpoint_name?: string | null;
  is_component?: boolean | null;
  folder_id?: string | null;
  project_id?: string | null;
  data?: unknown;
}

export interface WorkflowOwnerMetadata {
  owner_id?: string | null;
  owner_username?: string | null;
  owner_email?: string | null;
  owner_profile_image?: string | null;
}

export interface WorkflowAssignmentMetadata {
  id: string;
  assigned_by: string;
  assigned_at: string;
  is_active: boolean;
  removed_by?: string | null;
  removed_at?: string | null;
}

export interface GroupWorkflowListItem {
  workflow: WorkflowBasicInfo;
  owner: WorkflowOwnerMetadata;
  assignment: WorkflowAssignmentMetadata;
  received_marker?: ReceivedWorkflowMarker | null;
  received?: boolean;
  can_view?: boolean | null;
  can_edit?: boolean | null;
  can_run?: boolean | null;
  can_distribute?: boolean | null;
}

export type GroupWorkflowDetail = GroupWorkflowListItem;

export interface DistributionTarget {
  id: string;
  distribution_id: string;
  target_user_id: string;
  target_username?: string;
  target_flow_id?: string | null;
  status: string;
  error?: string | null;
  created_at: string;
}

export interface Distribution {
  id: string;
  source_flow_id?: string | null;
  source_owner_id: string;
  group_id: string;
  distributed_by: string;
  mode: string;
  sanitize_secrets: boolean;
  note?: string | null;
  created_at: string;
  targets?: DistributionTarget[];
}

export interface AuditLogItem {
  id: string;
  actor_user_id: string;
  actor_username?: string;
  action: string;
  object_type: string;
  object_id?: string | null;
  group_id?: string | null;
  target_user_id?: string | null;
  target_username?: string;
  metadata?: Record<string, unknown> | null;
  created_at: string;
}

export interface ReceivedWorkflowMarker {
  id?: string;
  workflow_id?: string;
  flow_id?: string;
  source_flow_id?: string | null;
  source_flow_name?: string;
  source_owner_id?: string;
  source_owner_username?: string;
  group_id?: string;
  group_name?: string;
  distribution_id?: string;
  target_flow_id?: string | null;
  distributed_by?: string;
  distributed_at?: string;
  status?: string;
  note?: string | null;
}

export interface CreateGroupRequest {
  name: string;
  description?: string | null;
  owner_user_ids: string[];
  permission_template?: string[] | null;
}

export interface UpdateGroupRequest {
  name?: string;
  description?: string | null;
  is_enabled?: boolean;
}

export interface AddGroupMemberRequest {
  user_id: string;
  role: RoleName;
}

export interface UpdateGroupMemberRoleRequest {
  role: RoleName;
}

export interface UpdateGroupPermissionsRequest {
  permissions: Array<
    Pick<GroupPermission, "object_type" | "action" | "is_enabled">
  >;
}

export interface WorkflowAssignmentRequest {
  flow_id: string;
  group_id: string;
}

export interface WorkflowDistributionRequest {
  target_user_ids?: string[];
  mode?: string;
  note?: string | null;
  all_active_members?: boolean;
  sanitize_secrets?: boolean;
  auto_assign_source_to_group?: boolean;
}

export interface AuditPaginationRequest {
  limit?: number;
  offset?: number;
  action?: string;
  object_type?: string;
  actor_user_id?: string;
  target_user_id?: string;
}

export interface PaginatedResponse<T> {
  items: T[];
  total?: number;
  limit?: number;
  offset?: number;
}

export type AuditPaginationResponse = PaginatedResponse<AuditLogItem>;

export interface UserSearchRequest {
  username: string;
  limit?: number;
}

export interface UserSearchResult {
  id: string;
  username: string;
  email?: string;
  profile_image?: string | null;
  is_active?: boolean;
  is_superuser?: boolean;
}

export type UserSearchResponse = UserSearchResult[];

export interface ReceivedWorkflowLookupRequest {
  flow_id?: string;
  target_flow_id?: string;
}

export type ReceivedWorkflowLookupResponse = ReceivedWorkflowMarker[];

export type GroupListResponse = Group[];
export type GroupMembersResponse = GroupMember[];
export type GroupPermissionsResponse = GroupPermission[];
export type GroupWorkflowListResponse = GroupWorkflowListItem[];
export type DistributionListResponse = Distribution[];
