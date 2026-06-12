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
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { useCreateGroup, useGetGroups } from "@/controllers/API/queries/rbac";
import CustomLoader from "@/customization/components/custom-loader";
import { useCustomNavigate } from "@/customization/hooks/use-custom-navigate";
import useAlertStore from "@/stores/alertStore";
import useAuthStore from "@/stores/authStore";
import type { CreateGroupRequest, Group } from "../../types";
import {
  EmptyState,
  GroupAuditTab,
  GroupDistributionsTab,
  GroupMembersTab,
  GroupOverviewTab,
  GroupPermissionsTab,
  GroupWorkflowsTab,
} from "./components";
import { type CountableGroup, formatDate, getCount } from "./components/utils";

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

type GroupWithCounts = Group & CountableGroup;

const tabs = [
  { value: "overview", label: "Overview" },
  { value: "members", label: "Members" },
  { value: "permissions", label: "Permissions" },
  { value: "workflows", label: "Workflows" },
  { value: "distributions", label: "Distributions" },
  { value: "audit", label: "Audit Logs" },
] as const;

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
  const [selectedGroup, setSelectedGroup] = useState<GroupWithCounts | null>(
    null,
  );
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [newGroupName, setNewGroupName] = useState("");
  const [newGroupDescription, setNewGroupDescription] = useState("");

  const { data, isLoading, isPending, isError } = useGetGroups({
    refetchOnWindowFocus: false,
  }) as QueryState<GroupWithCounts[]>;
  const { mutate: createGroup, isPending: isCreating } =
    useCreateGroup() as MutationState<CreateGroupRequest>;

  const groups = data ?? [];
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
    setIsCreateOpen(true);
  };

  const handleCreateGroup = () => {
    const name = newGroupName.trim();
    if (!name) return;
    createGroup(
      {
        name,
        description: newGroupDescription.trim() || null,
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
          <TableCell colSpan={9}>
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
          <TableCell colSpan={9}>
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
          <TableCell colSpan={9}>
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
        <TableCell>{group.created_by || "—"}</TableCell>
        <TableCell>{formatDate(group.created_at)}</TableCell>
        <TableCell>{formatDate(group.updated_at)}</TableCell>
        <TableCell className="text-right">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setSelectedGroup(group)}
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
        open={Boolean(selectedGroup)}
        onOpenChange={(open) => !open && setSelectedGroup(null)}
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
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setIsCreateOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={!newGroupName.trim() || isCreating}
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
