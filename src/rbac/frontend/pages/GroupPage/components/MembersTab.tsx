import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { useGetGroupMembers } from "@/controllers/API/queries/rbac";
import type { GroupMember } from "../../../types";
import { EmptyState } from "./EmptyState";
import { formatDate, getRoleName } from "./utils";

type MembersTabProps = {
  groupId: string;
};

type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};

export function MembersTab({ groupId }: MembersTabProps) {
  const { data, isLoading, isPending, isError } = useGetGroupMembers({
    groupId,
  }) as QueryState<GroupMember[]>;
  const members = data ?? [];

  if (isLoading || isPending) return <EmptyState title="Loading members…" />;
  if (isError) return <EmptyState title="Unable to load members" />;
  if (members.length === 0) {
    return (
      <EmptyState
        title="No members"
        description="This group does not have active members yet."
      />
    );
  }

  return (
    <div className="rounded-md border bg-background">
      <Table>
        <TableHeader className="bg-muted">
          <TableRow>
            <TableHead>User</TableHead>
            <TableHead>Email</TableHead>
            <TableHead>Role</TableHead>
            <TableHead>Status</TableHead>
            <TableHead>Added At</TableHead>
            <TableHead>Updated At</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {members.map((member) => (
            <TableRow key={member.id || member.user_id}>
              <TableCell className="font-medium">
                {member.username || member.user_id}
              </TableCell>
              <TableCell>{member.email || "—"}</TableCell>
              <TableCell>{getRoleName(member.role)}</TableCell>
              <TableCell>
                {member.is_active === false ? "Inactive" : "Active"}
              </TableCell>
              <TableCell>{formatDate(member.added_at)}</TableCell>
              <TableCell>{formatDate(member.updated_at)}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  );
}
