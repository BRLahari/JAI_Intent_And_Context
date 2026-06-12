import type { Group } from "../../../types";
import { formatDateTime, getRoleName } from "./utils";

type OverviewTabProps = {
  group: Group;
};

export function OverviewTab({ group }: OverviewTabProps) {
  const details = [
    ["Name", group.name],
    ["Description", group.description || "No description provided."],
    [
      "Current user role",
      getRoleName(
        group.current_user_role ?? group.membership_role ?? group.role,
      ),
    ],
    ["Created by", group.created_by || "—"],
    ["Created at", formatDateTime(group.created_at)],
    ["Updated by", group.updated_by || "—"],
    ["Updated at", formatDateTime(group.updated_at)],
    ["Disabled by", group.disabled_by || "—"],
    ["Disabled at", formatDateTime(group.disabled_at)],
  ];

  return (
    <div className="space-y-4">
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
