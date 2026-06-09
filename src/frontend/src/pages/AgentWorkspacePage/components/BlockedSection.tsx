import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun, ApprovalAction } from "../types";

type BlockedSectionProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  onResolveApproval?: (approvalId: string, action: ApprovalAction) => void;
  actionState?: Partial<Record<ApprovalAction, boolean>>;
  actionError?: Error | string | null;
};

const APPROVAL_ACTIONS: Array<{ action: ApprovalAction; label: string }> = [
  { action: "approve", label: "Approve" },
  { action: "deny", label: "Deny" },
  { action: "review", label: "Review" },
];

const isRealApprovalId = (approvalId: string): boolean => {
  const normalizedApprovalId = approvalId.trim();

  return (
    normalizedApprovalId.length > 0 && normalizedApprovalId !== "approval-none"
  );
};

const getActionErrorMessage = (error: Error | string | null | undefined) =>
  typeof error === "string" ? error : error?.message;

export function BlockedSection({
  run,
  theme,
  onResolveApproval,
  actionState,
  actionError,
}: BlockedSectionProps) {
  const blockedItems = [run.approval.title, ...run.uncertainty.reasons].filter(
    Boolean,
  );
  const shouldRenderApprovalActions =
    run.approval.pendingCount > 0 && isRealApprovalId(run.approval.id);
  const isApprovalActionInFlight = APPROVAL_ACTIONS.some(({ action }) =>
    Boolean(actionState?.[action]),
  );
  const actionErrorMessage = getActionErrorMessage(actionError);

  return (
    <section
      className="space-y-3 rounded-md border p-4"
      style={{
        borderColor: theme.panelBorder,
        backgroundColor: theme.surface,
        boxShadow: theme.shadowSoft,
      }}
    >
      <h3
        className="text-[11px] font-semibold uppercase tracking-wide"
        style={{ color: theme.warning }}
      >
        Blocked / unresolved
      </h3>
      <ul
        className="space-y-2 text-[12px]"
        style={{ color: theme.textPrimary }}
      >
        {blockedItems.map((item) => (
          <li key={item} className="flex items-start gap-2">
            <span
              className="mt-[6px] h-[5px] w-[5px] rounded-full"
              style={{ backgroundColor: theme.warning }}
            />
            <span>{item}</span>
          </li>
        ))}
        {blockedItems.length === 0 && (
          <li className="text-[12px]" style={{ color: theme.textTertiary }}>
            No blocked items.
          </li>
        )}
      </ul>
      {shouldRenderApprovalActions && (
        <div className="space-y-2">
          <div className="flex flex-wrap gap-2">
            {APPROVAL_ACTIONS.map(({ action, label }) => (
              <button
                key={action}
                type="button"
                className="rounded-md border px-3 py-1.5 text-[12px] font-semibold transition disabled:cursor-not-allowed disabled:opacity-60"
                style={{
                  borderColor: theme.pillBorder,
                  backgroundColor:
                    action === "approve" ? theme.surfaceGreen : theme.pillBg,
                  color:
                    action === "deny"
                      ? theme.error
                      : action === "approve"
                        ? theme.success
                        : theme.textPrimary,
                }}
                disabled={isApprovalActionInFlight || !onResolveApproval}
                onClick={() => onResolveApproval?.(run.approval.id, action)}
              >
                {label}
              </button>
            ))}
          </div>
          {actionErrorMessage && (
            <p className="text-[12px]" style={{ color: theme.error }}>
              {actionErrorMessage}
            </p>
          )}
        </div>
      )}
    </section>
  );
}
