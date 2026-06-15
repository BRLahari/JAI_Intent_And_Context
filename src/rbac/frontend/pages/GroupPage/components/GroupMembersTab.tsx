import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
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
import {
  useAddGroupMember,
  useDeleteGroupMember,
  useGetGroupMembers,
  useSearchGroupUsers,
  useUpdateGroupMemberRole,
} from "@/controllers/API/queries/rbac";
import useAlertStore from "@/stores/alertStore";
import type {
  Group,
  GroupMember,
  RoleName,
  UserSearchResult,
} from "../../../types";
import { EmptyState } from "./EmptyState";
import { formatDate, getRoleName, isRole } from "./utils";

type GroupMembersTabProps = {
  group: Group;
};

type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};

type MutationState<TVariables = void> = {
  mutate: (
    variables: TVariables,
    options?: { onSuccess?: () => void; onError?: (error: unknown) => void },
  ) => void;
  isPending?: boolean;
};

const roleOptions: RoleName[] = ["USER", "ADMIN", "OWNER"];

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
  return "Unexpected RBAC member request failure.";
};

function MemberRow({
  currentUserRole,
  groupId,
  member,
}: {
  currentUserRole: string;
  groupId: string;
  member: GroupMember;
}) {
  const setSuccessData = useAlertStore((state) => state.setSuccessData);
  const setErrorData = useAlertStore((state) => state.setErrorData);
  const memberRole = getRoleName(member.role);
  const [nextRole, setNextRole] = useState(memberRole);
  const isAdminActor = isRole(currentUserRole, "ADMIN");
  const isOwnerActor = isRole(currentUserRole, "OWNER");
  const actorRoleKnown = isAdminActor || isOwnerActor;
  const targetIsPrivileged =
    isRole(memberRole, "OWNER") || isRole(memberRole, "ADMIN");
  const hideAdminActions = isAdminActor && targetIsPrivileged;
  const ownerConstraintMessage = isOwnerActor && isRole(memberRole, "OWNER");
  const unknownRoleMessage = !actorRoleKnown;
  const canShowActions =
    member.is_active !== false && actorRoleKnown && !hideAdminActions;
  const manageableRoleOptions =
    isAdminActor || isOwnerActor ? ["USER"] : roleOptions;
  const { mutate: updateRole, isPending: isUpdating } =
    useUpdateGroupMemberRole({
      groupId,
      userId: member.user_id,
    }) as MutationState<{ role: RoleName }>;
  const { mutate: removeMember, isPending: isRemoving } = useDeleteGroupMember({
    groupId,
    userId: member.user_id,
  }) as MutationState<void>;

  const handleRoleChange = () => {
    updateRole(
      { role: nextRole as RoleName },
      {
        onSuccess: () => setSuccessData({ title: "Member role updated" }),
        onError: (error) =>
          setErrorData({
            title: "Unable to update member role",
            list: [getErrorMessage(error)],
          }),
      },
    );
  };

  const handleRemove = () => {
    removeMember(undefined as void, {
      onSuccess: () => setSuccessData({ title: "Member removed" }),
      onError: (error) =>
        setErrorData({
          title: "Unable to remove member",
          list: [getErrorMessage(error)],
        }),
    });
  };

  return (
    <TableRow key={member.id || member.user_id}>
      <TableCell className="font-medium">
        <div className="flex flex-col">
          <span>{member.username || member.user_id}</span>
          {member.email ? (
            <span className="text-xs text-muted-foreground">
              {member.email}
            </span>
          ) : null}
        </div>
      </TableCell>
      <TableCell>{memberRole}</TableCell>
      <TableCell>{member.is_active === false ? "No" : "Yes"}</TableCell>
      <TableCell>{member.added_by || "—"}</TableCell>
      <TableCell>{formatDate(member.added_at)}</TableCell>
      <TableCell>{member.removed_by || "—"}</TableCell>
      <TableCell>{formatDate(member.removed_at)}</TableCell>
      <TableCell>
        {ownerConstraintMessage ? (
          <p className="mb-2 max-w-56 text-xs text-muted-foreground">
            OWNER members cannot be removed or downgraded from this UI; backend
            constraints also protect the last active OWNER.
          </p>
        ) : null}
        {hideAdminActions ? (
          <span className="text-xs text-muted-foreground">
            ADMIN users cannot manage OWNER or ADMIN members.
          </span>
        ) : null}
        {unknownRoleMessage ? (
          <span className="text-xs text-muted-foreground">
            Your group role could not be determined. Member actions are
            disabled.
          </span>
        ) : null}
        {canShowActions && !ownerConstraintMessage ? (
          <div className="flex flex-wrap items-center gap-2">
            <Select value={nextRole} onValueChange={setNextRole}>
              <SelectTrigger className="h-8 w-28">
                <SelectValue placeholder="Role" />
              </SelectTrigger>
              <SelectContent>
                {manageableRoleOptions.map((role) => (
                  <SelectItem key={role} value={role}>
                    {role}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              size="xs"
              variant="primary"
              disabled={nextRole === memberRole || isUpdating}
              loading={isUpdating}
              onClick={handleRoleChange}
            >
              Change Role
            </Button>
            <Button
              size="xs"
              variant="destructive"
              disabled={isRemoving}
              loading={isRemoving}
              onClick={handleRemove}
            >
              Remove
            </Button>
          </div>
        ) : null}
      </TableCell>
    </TableRow>
  );
}

export function GroupMembersTab({ group }: GroupMembersTabProps) {
  const groupId = group.id;
  const setSuccessData = useAlertStore((state) => state.setSuccessData);
  const setErrorData = useAlertStore((state) => state.setErrorData);
  const [search, setSearch] = useState("");
  const [selectedUserId, setSelectedUserId] = useState("");
  const [selectedRole, setSelectedRole] = useState<RoleName>("USER");
  const currentUserRole = getRoleName(
    group.current_user_role ?? group.membership_role ?? group.role,
  );
  const currentUserIsAdmin = isRole(currentUserRole, "ADMIN");
  const addRoleOptions = currentUserIsAdmin ? ["USER"] : roleOptions;

  const { data, isLoading, isPending, isError } = useGetGroupMembers({
    groupId,
  }) as QueryState<GroupMember[]>;
  const { data: searchResults } = useSearchGroupUsers(
    { username: search.trim(), limit: 10 },
    { enabled: search.trim().length > 1 },
  ) as QueryState<UserSearchResult[]>;
  const { mutate: addMember, isPending: isAdding } = useAddGroupMember({
    groupId,
  }) as MutationState<{ user_id: string; role: RoleName }>;

  const members = data ?? [];
  const filteredMembers = useMemo(() => {
    const normalizedSearch = search.trim().toLowerCase();
    if (!normalizedSearch) return members;
    return members.filter((member) =>
      [member.username, member.email, member.user_id]
        .filter(Boolean)
        .some((value) => value?.toLowerCase().includes(normalizedSearch)),
    );
  }, [members, search]);

  const handleAddMember = () => {
    if (!selectedUserId) return;
    addMember(
      { user_id: selectedUserId, role: selectedRole },
      {
        onSuccess: () => {
          setSelectedUserId("");
          setSelectedRole("USER");
          setSuccessData({ title: "Member added" });
        },
        onError: (error) =>
          setErrorData({
            title: "Unable to add member",
            list: [getErrorMessage(error)],
          }),
      },
    );
  };

  if (isLoading || isPending) return <EmptyState title="Loading members…" />;
  if (isError) return <EmptyState title="Unable to load members" />;

  return (
    <div className="space-y-4">
      <div className="rounded-md border bg-background p-4">
        <div className="grid gap-3 lg:grid-cols-[1fr_1fr_auto] lg:items-end">
          <div className="space-y-2">
            <label className="text-sm font-medium" htmlFor="rbac-member-search">
              Username search
            </label>
            <Input
              id="rbac-member-search"
              placeholder="Search username or email"
              value={search}
              onChange={(event) => setSearch(event.target.value)}
            />
          </div>
          <div className="space-y-2">
            <label className="text-sm font-medium" htmlFor="rbac-add-user">
              Add user
            </label>
            <Select value={selectedUserId} onValueChange={setSelectedUserId}>
              <SelectTrigger id="rbac-add-user">
                <SelectValue placeholder="Select a searched user" />
              </SelectTrigger>
              <SelectContent>
                {(searchResults ?? []).map((user) => (
                  <SelectItem key={user.id} value={user.id}>
                    {user.username} {user.email ? `(${user.email})` : ""}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={selectedRole}
              onValueChange={(role) => setSelectedRole(role as RoleName)}
            >
              <SelectTrigger className="w-28">
                <SelectValue placeholder="Role" />
              </SelectTrigger>
              <SelectContent>
                {addRoleOptions.map((role) => (
                  <SelectItem key={role} value={role}>
                    {role}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button
              variant="primary"
              disabled={!selectedUserId || isAdding}
              loading={isAdding}
              onClick={handleAddMember}
            >
              Add User
            </Button>
          </div>
        </div>
        <p className="mt-3 text-xs text-muted-foreground">
          ADMIN users can only add or remove USER members. OWNER constraints are
          shown here for clarity, but the backend remains the source of truth.
        </p>
      </div>

      {filteredMembers.length === 0 ? (
        <EmptyState
          title="No members"
          description="This group does not have matching members yet."
        />
      ) : (
        <div className="overflow-auto rounded-md border bg-background">
          <Table>
            <TableHeader className="bg-muted">
              <TableRow>
                <TableHead>Username</TableHead>
                <TableHead>Role</TableHead>
                <TableHead>Active</TableHead>
                <TableHead>Added By</TableHead>
                <TableHead>Added At</TableHead>
                <TableHead>Removed By</TableHead>
                <TableHead>Removed At</TableHead>
                <TableHead>Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {filteredMembers.map((member) => (
                <MemberRow
                  key={member.id || member.user_id}
                  currentUserRole={currentUserRole}
                  groupId={groupId}
                  member={member}
                />
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </div>
  );
}
