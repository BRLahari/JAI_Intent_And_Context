import { useMemo, useState } from "react";
import IconComponent from "@/components/common/genericIconComponent";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import {
  useCreateGroup,
  useGetGroup,
  useGetGroups,
  useSearchGroupUsers,
} from "@/controllers/API/queries/rbac";
import CustomLoader from "@/customization/components/custom-loader";
import { useCustomNavigate } from "@/customization/hooks/use-custom-navigate";
import useAlertStore from "@/stores/alertStore";
import useAuthStore from "@/stores/authStore";
import type { CreateGroupRequest, Group, UserSearchResult } from "../../types";
import {
  EmptyState,
  GroupAuditTab,
  GroupDistributionsTab,
  GroupMembersTab,
  GroupOverviewTab,
  GroupPermissionsTab,
  GroupWorkflowsTab,
} from "./components";
import { formatDate, getCount } from "./components/utils";

type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};

type MutationState<TVariables> = {
  mutate: (
    variables: TVariables,
    options?: {
      onSuccess?: () => void;
      onError?: (error: unknown) => void;
    },
  ) => void;
  isPending?: boolean;
};

const tabs = [
  { value: "overview", label: "Overview" },
  { value: "members", label: "Members" },
  { value: "permissions", label: "Permissions" },
  { value: "workflows", label: "Workflows" },
  { value: "distributions", label: "Distributions" },
  { value: "audit", label: "Audit Logs" },
] as const;

const permissionTemplateOptions = [
  {
    value: "standard",
    label: "Standard workflow collaboration",
    permissions: [
      "Workflow:Create",
      "Workflow:Read",
      "Workflow:Update",
      "Workflow:Delete",
      "Workflow:Execute",
      "Workflow:AssignToGroup",
      "Workflow:Distribute",
      "Workflow:ViewHistory",
      "Workflow:ViewMessages",
      "Workflow:ViewLogs",
      "Project:ReadLinked",
      "Group:Read",
      "Group:ManageMembers",
    ],
  },
  {
    value: "read-only",
    label: "Read-only workflow access",
    permissions: [
      "Workflow:Read",
      "Workflow:ViewHistory",
      "Workflow:ViewMessages",
      "Workflow:ViewLogs",
      "Project:ReadLinked",
      "Group:Read",
    ],
  },
] as const;

const getPermissionTemplate = (templateValue: string) =>
  permissionTemplateOptions.find((template) => template.value === templateValue)
    ?.permissions;

const mergeSelectedGroup = (
  detail?: Group,
  listGroup?: Group | null,
): Group | null => {
  if (!detail) return listGroup ?? null;
  if (!listGroup) return detail;

  const currentUserRole =
    detail.current_user_role ??
    detail.membership_role ??
    listGroup.current_user_role ??
    listGroup.membership_role ??
    null;
  const membershipRole =
    detail.membership_role ??
    detail.current_user_role ??
    listGroup.membership_role ??
    listGroup.current_user_role ??
    null;

  return {
    ...listGroup,
    ...detail,
    current_user_role: currentUserRole,
    membership_role: membershipRole,
  };
};

const getErrorMessage = (error: unknown) => {
  if (
    typeof error === "object" &&
    error !== null &&
    "response" in error &&
    typeof error.response === "object" &&
    error.response !== null &&
    "data" in error.response &&
    typeof error.response.data === "object" &&
    error.response.data !== null &&
    "detail" in error.response.data
  ) {
    return String(error.response.data.detail);
  }
  return "Unexpected RBAC request failure.";
};

export default function GroupPage() {
  const navigate = useCustomNavigate();
  const isSuperuser = useAuthStore((state) =>
    Boolean(state.userData?.is_superuser ?? state.isAdmin),
  );
  const setSuccessData = useAlertStore((state) => state.setSuccessData);
  const setErrorData = useAlertStore((state) => state.setErrorData);
  const [search, setSearch] = useState("");
  const [selectedGroupId, setSelectedGroupId] = useState<string | null>(null);
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [newGroupName, setNewGroupName] = useState("");
  const [newGroupDescription, setNewGroupDescription] = useState("");
  const [newGroupOwnerSearch, setNewGroupOwnerSearch] = useState("");
  const [newGroupOwnerId, setNewGroupOwnerId] = useState("");
  const [newGroupPermissionTemplate, setNewGroupPermissionTemplate] =
    useState("");

  const { data, isLoading, isPending, isError } = useGetGroups({
    refetchOnWindowFocus: false,
  }) as QueryState<Group[]>;
  const { mutate: createGroup, isPending: isCreating } =
    useCreateGroup() as MutationState<CreateGroupRequest>;
  const { data: ownerSearchResults } = useSearchGroupUsers(
    { username: newGroupOwnerSearch.trim(), limit: 10 },
    { enabled: newGroupOwnerSearch.trim().length > 1 && isCreateOpen },
  ) as QueryState<UserSearchResult[]>;

  const groups = data ?? [];
  const listSelectedGroup = useMemo(
    () => groups.find((group) => group.id === selectedGroupId) ?? null,
    [groups, selectedGroupId],
  );
  const { data: selectedGroupDetail } = useGetGroup(
    { groupId: selectedGroupId ?? "" },
    {
      enabled: Boolean(selectedGroupId),
      retry: false,
      refetchOnWindowFocus: false,
      throwOnError: false,
    },
  ) as QueryState<Group>;
  const selectedGroup = useMemo(
    () => mergeSelectedGroup(selectedGroupDetail, listSelectedGroup),
    [selectedGroupDetail, listSelectedGroup],
  );

  const filteredGroups = useMemo(() => {
    const normalizedSearch = search.trim().toLowerCase();
    if (!normalizedSearch) return groups;
    return groups.filter((group) => {
      return [group.name, group.description, group.created_by]
        .filter(Boolean)
        .some((value) => value?.toLowerCase().includes(normalizedSearch));
    });
  }, [groups, search]);

  const openCreateDialog = () => {
    setNewGroupName("");
    setNewGroupDescription("");
    setNewGroupOwnerSearch("");
    setNewGroupOwnerId("");
    setNewGroupPermissionTemplate("");
    setIsCreateOpen(true);
  };

  const handleCreateGroup = () => {
    const name = newGroupName.trim();
    const permissionTemplate = getPermissionTemplate(
      newGroupPermissionTemplate,
    );
    if (!name || !newGroupOwnerId || !permissionTemplate) return;
    createGroup(
      {
        name,
        description: newGroupDescription.trim() || null,
        owner_user_ids: [newGroupOwnerId],
        permission_template: [...permissionTemplate],
      },
      {
        onSuccess: () => {
          setIsCreateOpen(false);
          setSuccessData({ title: "Group created" });
        },
        onError: (error) => {
          setErrorData({
            title: "Unable to create group",
            list: [getErrorMessage(error)],
          });
        },
      },
    );
  };

  const renderTableBody = () => {
    if (isLoading || isPending) {
      return (
        <TableRow>
          <TableCell colSpan={10}>
            <div className="flex h-48 items-center justify-center">
              <CustomLoader remSize={8} />
            </div>
          </TableCell>
        </TableRow>
      );
    }

    if (isError) {
      return (
        <TableRow>
          <TableCell colSpan={10}>
            <EmptyState
              title="Unable to load groups"
              description="Check your access or try again later."
            />
          </TableCell>
        </TableRow>
      );
    }

    if (filteredGroups.length === 0) {
      return (
        <TableRow>
          <TableCell colSpan={10}>
            <EmptyState
              title="No groups found"
              description="Try a different search term or create a new group."
            />
          </TableCell>
        </TableRow>
      );
    }

    return filteredGroups.map((group) => (
      <TableRow key={group.id}>
        <TableCell className="font-medium">
          <div className="flex flex-col">
            <span>{group.name}</span>
            {group.description ? (
              <span className="line-clamp-1 text-xs text-muted-foreground">
                {group.description}
              </span>
            ) : null}
          </div>
        </TableCell>
        <TableCell>
          <span
            className={
              group.is_enabled === false
                ? "rounded-full bg-destructive px-2.5 py-1 text-xs font-semibold text-destructive-foreground"
                : "rounded-full bg-primary px-2.5 py-1 text-xs font-semibold text-primary-foreground"
            }
          >
            {group.is_enabled === false ? "No" : "Yes"}
          </span>
        </TableCell>
        <TableCell>{getCount(group.owner_count)}</TableCell>
        <TableCell>{getCount(group.admin_count)}</TableCell>
        <TableCell>{getCount(group.member_count)}</TableCell>
        <TableCell>{getCount(group.workflow_count)}</TableCell>
        <TableCell>{group.created_by || "—"}</TableCell>
        <TableCell>{formatDate(group.created_at)}</TableCell>
        <TableCell>{formatDate(group.updated_at)}</TableCell>
        <TableCell className="text-right">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setSelectedGroupId(group.id)}
            aria-label={`View ${group.name} details`}
          >
            View
          </Button>
        </TableCell>
      </TableRow>
    ));
  };

  return (
    <div className="admin-page-panel flex h-full flex-col pb-8">
      <div className="main-page-nav-arrangement">
        <span className="main-page-nav-title">
          <Button variant="ghost" size="icon" onClick={() => navigate(-1)}>
            <IconComponent name="ChevronLeft" className="w-5" />
          </Button>
          <IconComponent name="UsersRound" className="w-6" />
          Groups
        </span>
      </div>
      <span className="admin-page-description-text">
        Manage RBAC groups, memberships, permissions, workflow assignments,
        distributions, and audit activity.
      </span>

      <div className="flex w-full flex-col gap-3 md:flex-row md:items-center md:justify-between">
        <div className="flex w-full items-center gap-4 md:w-96">
          <Input
            placeholder="Search groups"
            value={search}
            onChange={(event) => setSearch(event.target.value)}
          />
          {search.length > 0 ? (
            <button
              className="cursor-pointer"
              onClick={() => setSearch("")}
              type="button"
              aria-label="Clear group search"
            >
              <IconComponent name="X" className="w-6 text-foreground" />
            </button>
          ) : (
            <IconComponent name="Search" className="w-6 text-foreground" />
          )}
        </div>
        {isSuperuser ? (
          <Button variant="primary" onClick={openCreateDialog}>
            New Group
          </Button>
        ) : null}
      </div>

      <div className="my-4 flex-1 overflow-auto rounded-md border bg-background custom-scroll">
        <Table className="table-fixed outline-1">
          <TableHeader className="bg-muted outline-1">
            <TableRow>
              <TableHead className="h-10">Name</TableHead>
              <TableHead className="h-10">Enabled</TableHead>
              <TableHead className="h-10">Owner Count</TableHead>
              <TableHead className="h-10">Admin Count</TableHead>
              <TableHead className="h-10">Member Count</TableHead>
              <TableHead className="h-10">Workflow Count</TableHead>
              <TableHead className="h-10">Created By</TableHead>
              <TableHead className="h-10">Created At</TableHead>
              <TableHead className="h-10">Updated At</TableHead>
              <TableHead className="h-10 text-right">Actions</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>{renderTableBody()}</TableBody>
        </Table>
      </div>

      <Dialog
        open={Boolean(selectedGroupId)}
        onOpenChange={(open) => !open && setSelectedGroupId(null)}
      >
        <DialogContent className="max-h-[85vh] max-w-5xl overflow-y-auto">
          {selectedGroup ? (
            <>
              <DialogHeader>
                <DialogTitle>{selectedGroup.name}</DialogTitle>
                <DialogDescription>
                  Review group details and related RBAC records.
                </DialogDescription>
              </DialogHeader>
              <Tabs defaultValue="overview" className="w-full">
                <TabsList className="flex h-auto flex-wrap justify-start border-b">
                  {tabs.map((tab) => (
                    <TabsTrigger key={tab.value} value={tab.value}>
                      {tab.label}
                    </TabsTrigger>
                  ))}
                </TabsList>
                <TabsContent value="overview">
                  <GroupOverviewTab group={selectedGroup} />
                </TabsContent>
                <TabsContent value="members">
                  <GroupMembersTab group={selectedGroup} />
                </TabsContent>
                <TabsContent value="permissions">
                  <GroupPermissionsTab group={selectedGroup} />
                </TabsContent>
                <TabsContent value="workflows">
                  <GroupWorkflowsTab groupId={selectedGroup.id} />
                </TabsContent>
                <TabsContent value="distributions">
                  <GroupDistributionsTab groupId={selectedGroup.id} />
                </TabsContent>
                <TabsContent value="audit">
                  <GroupAuditTab groupId={selectedGroup.id} />
                </TabsContent>
              </Tabs>
            </>
          ) : null}
        </DialogContent>
      </Dialog>

      <Dialog open={isCreateOpen} onOpenChange={setIsCreateOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>New Group</DialogTitle>
            <DialogDescription>
              Create a group that can receive members, permissions, and workflow
              assignments.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-2">
              <label className="text-sm font-medium" htmlFor="rbac-group-name">
                Name
              </label>
              <Input
                id="rbac-group-name"
                value={newGroupName}
                onChange={(event) => setNewGroupName(event.target.value)}
                placeholder="Group name"
              />
            </div>
            <div className="space-y-2">
              <label
                className="text-sm font-medium"
                htmlFor="rbac-group-description"
              >
                Description
              </label>
              <Input
                id="rbac-group-description"
                value={newGroupDescription}
                onChange={(event) => setNewGroupDescription(event.target.value)}
                placeholder="Optional description"
              />
            </div>
            <div className="space-y-2">
              <label
                className="text-sm font-medium"
                htmlFor="rbac-group-owner-search"
              >
                Owner username search
              </label>
              <Input
                id="rbac-group-owner-search"
                value={newGroupOwnerSearch}
                onChange={(event) => {
                  setNewGroupOwnerSearch(event.target.value);
                  setNewGroupOwnerId("");
                }}
                placeholder="Search owner username"
              />
            </div>
            <div className="space-y-2">
              <label className="text-sm font-medium" htmlFor="rbac-group-owner">
                Initial owner
              </label>
              <Select
                value={newGroupOwnerId}
                onValueChange={setNewGroupOwnerId}
              >
                <SelectTrigger id="rbac-group-owner">
                  <SelectValue placeholder="Select an owner" />
                </SelectTrigger>
                <SelectContent>
                  {(ownerSearchResults ?? []).map((user) => (
                    <SelectItem key={user.id} value={user.id}>
                      {user.username} {user.email ? `(${user.email})` : ""}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <label
                className="text-sm font-medium"
                htmlFor="rbac-group-permission-template"
              >
                Permission template
              </label>
              <Select
                value={newGroupPermissionTemplate}
                onValueChange={setNewGroupPermissionTemplate}
              >
                <SelectTrigger id="rbac-group-permission-template">
                  <SelectValue placeholder="Select a permission template" />
                </SelectTrigger>
                <SelectContent>
                  {permissionTemplateOptions.map((template) => (
                    <SelectItem key={template.value} value={template.value}>
                      {template.label}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setIsCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={
                !newGroupName.trim() ||
                !newGroupOwnerId ||
                !newGroupPermissionTemplate ||
                isCreating
              }
              loading={isCreating}
              onClick={handleCreateGroup}
            >
              Create Group
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
