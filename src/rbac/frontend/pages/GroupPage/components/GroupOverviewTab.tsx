import type { Group } from "../../../types";
import {
  type CountableGroup,
  formatDateTime,
  getCount,
  getRoleName,
  isRole,
} from "./utils";

type GroupOverviewTabProps = {
  group: Group & CountableGroup;
};

export function GroupOverviewTab({ group }: GroupOverviewTabProps) {
  const currentUserRole = getRoleName(
    group.current_user_role ?? group.membership_role ?? group.role,
  );
  const isCurrentUserOwner = isRole(currentUserRole, "OWNER");
  const ownerCount = getCount(group.owner_count);
  const adminCount = getCount(group.admin_count);
  const memberCount = getCount(group.member_count);
  const workflowCount = getCount(group.workflow_count);
  const ownerConstraintsAreRelevant = isCurrentUserOwner && ownerCount > 0;

  const details = [
    ["Name", group.name],
    ["Description", group.description || "No description provided."],
    ["Enabled", group.is_enabled === false ? "No" : "Yes"],
    ["Current user role", currentUserRole],
    ["Created by", group.created_by || "—"],
    ["Created at", formatDateTime(group.created_at)],
    ["Updated by", group.updated_by || "—"],
    ["Updated at", formatDateTime(group.updated_at)],
    ["Disabled by", group.disabled_by || "—"],
    ["Disabled at", formatDateTime(group.disabled_at)],
  ];

  return (
    <div className="space-y-4">
      {ownerConstraintsAreRelevant ? (
        <div className="rounded-md border border-warning-foreground bg-warning-foreground/10 p-4 text-sm text-foreground">
          <p className="font-semibold">OWNER management constraints apply.</p>
          <p className="mt-1 text-muted-foreground">
            OWNER members can manage ADMIN and USER members, but cannot remove
            or downgrade another OWNER. The last active OWNER is protected by
            the backend.
          </p>
        </div>
      ) : null}

      <div className="flex items-center justify-between rounded-md border bg-background p-4">
        <div>
          <h3 className="text-lg font-semibold">{group.name}</h3>
          <p className="text-sm text-muted-foreground">
            {group.description || "No description provided."}
          </p>
        </div>
        <span
          className={
            group.is_enabled === false
              ? "rounded-full bg-destructive px-2.5 py-1 text-xs font-semibold text-destructive-foreground"
              : "rounded-full bg-primary px-2.5 py-1 text-xs font-semibold text-primary-foreground"
          }
        >
          {group.is_enabled === false ? "Disabled" : "Enabled"}
        </span>
      </div>

      <dl className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {[
          ["Owners", ownerCount],
          ["Admins", adminCount],
          ["Members", memberCount],
          ["Workflows", workflowCount],
        ].map(([label, value]) => (
          <div key={label} className="rounded-md border bg-background p-3">
            <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {label}
            </dt>
            <dd className="mt-1 text-2xl font-semibold text-foreground">
              {value}
            </dd>
          </div>
        ))}
      </dl>

      <dl className="grid gap-3 sm:grid-cols-2">
        {details.map(([label, value]) => (
          <div key={label} className="rounded-md border bg-background p-3">
            <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {label}
            </dt>
            <dd className="mt-1 break-words text-sm text-foreground">
              {value}
            </dd>
          </div>
        ))}
      </dl>
    </div>
  );
}
