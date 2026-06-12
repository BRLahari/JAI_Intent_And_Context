import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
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
import { useGetRefreshFlowsQuery } from "@/controllers/API/queries/flows/use-get-refresh-flows-query";
import {
  useDistributeGroupWorkflow,
  useGetGroupDistributions,
  useGetGroupMembers,
} from "@/controllers/API/queries/rbac";
import useAlertStore from "@/stores/alertStore";
import useAuthStore from "@/stores/authStore";
import type { FlowType, PaginatedFlowsType } from "@/types/flow";
import type {
  Distribution,
  GroupMember,
  WorkflowDistributionRequest,
} from "../../../types";
import { EmptyState } from "./EmptyState";
import { formatDate } from "./utils";

type GroupDistributionsTabProps = { groupId: string };
type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
};
type MutationState<_TData, TVariables> = {
  mutate: (
    variables: TVariables,
    options?: { onSuccess?: () => void; onError?: (error: unknown) => void },
  ) => void;
  isPending?: boolean;
};

const getFlows = (data?: FlowType[] | PaginatedFlowsType) => {
  if (!data) return [];
  return Array.isArray(data) ? data : data.items;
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
  return "Unexpected RBAC distribution request failure.";
};

export function GroupDistributionsTab({ groupId }: GroupDistributionsTabProps) {
  const currentUserId = useAuthStore((state) => state.userData?.id);
  const isSuperuser = useAuthStore((state) =>
    Boolean(state.userData?.is_superuser ?? state.isAdmin),
  );
  const setSuccessData = useAlertStore((state) => state.setSuccessData);
  const setErrorData = useAlertStore((state) => state.setErrorData);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [selectedFlowId, setSelectedFlowId] = useState("");
  const [targetMode, setTargetMode] = useState<"all" | "selected">("all");
  const [selectedTargetIds, setSelectedTargetIds] = useState<string[]>([]);
  const [excludeSelf, setExcludeSelf] = useState(true);
  const [sanitizeSecrets, setSanitizeSecrets] = useState(true);

  const { data, isLoading, isPending, isError } = useGetGroupDistributions({
    groupId,
  }) as QueryState<Distribution[]>;
  const { data: membersData } = useGetGroupMembers({ groupId }) as QueryState<
    GroupMember[]
  >;
  const { data: allFlowsData } = useGetRefreshFlowsQuery(
    { get_all: true },
    { enabled: isModalOpen },
  ) as QueryState<FlowType[] | PaginatedFlowsType>;
  const { mutate: distributeWorkflow, isPending: isSubmitting } =
    useDistributeGroupWorkflow({
      groupId,
      flowId: selectedFlowId,
    }) as MutationState<Distribution, WorkflowDistributionRequest>;

  const activeTargets = useMemo(() => {
    return (membersData ?? []).filter((member) => {
      if (member.is_active === false) return false;
      if (excludeSelf && member.user_id === currentUserId) return false;
      return true;
    });
  }, [currentUserId, excludeSelf, membersData]);

  const ownWorkflows = useMemo(() => {
    return getFlows(allFlowsData).filter(
      (flow) => isSuperuser || !flow.user_id || flow.user_id === currentUserId,
    );
  }, [allFlowsData, currentUserId, isSuperuser]);

  const distributions = data ?? [];

  const handleToggleTarget = (userId: string, checked: boolean) => {
    setSelectedTargetIds((current) =>
      checked
        ? [...new Set([...current, userId])]
        : current.filter((id) => id !== userId),
    );
  };

  const handleSubmit = () => {
    if (!selectedFlowId) return;
    const targetUserIds =
      targetMode === "all"
        ? activeTargets.map((member) => member.user_id)
        : selectedTargetIds;
    distributeWorkflow(
      {
        target_user_ids: targetUserIds,
        mode: "COPY",
        sanitize_secrets: sanitizeSecrets,
      },
      {
        onSuccess: () => {
          setIsModalOpen(false);
          setSelectedFlowId("");
          setSelectedTargetIds([]);
          setTargetMode("all");
          setExcludeSelf(true);
          setSanitizeSecrets(true);
          setSuccessData({ title: "Distribution submitted" });
        },
        onError: (error) =>
          setErrorData({
            title: "Unable to distribute workflow",
            list: [getErrorMessage(error)],
          }),
      },
    );
  };

  if (isLoading || isPending)
    return <EmptyState title="Loading distributions…" />;
  if (isError) return <EmptyState title="Unable to load distributions" />;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between rounded-md border bg-background p-4">
        <div>
          <h3 className="font-semibold">Distribution history</h3>
          <p className="text-sm text-muted-foreground">
            Distributions copy a source workflow to active group members.
          </p>
        </div>
        <Button variant="primary" onClick={() => setIsModalOpen(true)}>
          New Distribution
        </Button>
      </div>

      {distributions.length === 0 ? (
        <EmptyState
          title="No distributions"
          description="No workflow distributions have been created for this group."
        />
      ) : (
        <div className="overflow-auto rounded-md border bg-background">
          <Table>
            <TableHeader className="bg-muted">
              <TableRow>
                <TableHead>Source Workflow</TableHead>
                <TableHead>Distributed By</TableHead>
                <TableHead>Target User</TableHead>
                <TableHead>Target Flow</TableHead>
                <TableHead>Status</TableHead>
                <TableHead>created_at</TableHead>
                <TableHead>Error</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {distributions.flatMap((distribution) => {
                const targets = distribution.targets?.length
                  ? distribution.targets
                  : [undefined];
                return targets.map((target, index) => (
                  <TableRow key={`${distribution.id}-${target?.id ?? index}`}>
                    <TableCell className="font-medium">
                      {distribution.source_flow_id || "—"}
                    </TableCell>
                    <TableCell>{distribution.distributed_by}</TableCell>
                    <TableCell>
                      {target?.target_username || target?.target_user_id || "—"}
                    </TableCell>
                    <TableCell>{target?.target_flow_id || "—"}</TableCell>
                    <TableCell>{target?.status || "—"}</TableCell>
                    <TableCell>
                      {formatDate(
                        target?.created_at ?? distribution.created_at,
                      )}
                    </TableCell>
                    <TableCell className="max-w-64 break-words">
                      {target?.error || distribution.note || "—"}
                    </TableCell>
                  </TableRow>
                ));
              })}
            </TableBody>
          </Table>
        </div>
      )}

      <Dialog open={isModalOpen} onOpenChange={setIsModalOpen}>
        <DialogContent className="max-h-[85vh] overflow-y-auto">
          <DialogHeader>
            <DialogTitle>Distribute workflow</DialogTitle>
            <DialogDescription>
              Select one of your workflows, then distribute it to selected
              active members or all active members.
            </DialogDescription>
          </DialogHeader>
          <div className="space-y-4">
            <div className="space-y-2">
              <label className="text-sm font-medium">Source own workflow</label>
              <Select value={selectedFlowId} onValueChange={setSelectedFlowId}>
                <SelectTrigger>
                  <SelectValue placeholder="Select workflow" />
                </SelectTrigger>
                <SelectContent>
                  {ownWorkflows.map((flow) => (
                    <SelectItem key={flow.id} value={flow.id}>
                      {flow.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>

            <div className="rounded-md border bg-muted/30 p-3 text-sm">
              <p className="font-medium">Sanitize notice</p>
              <p className="text-muted-foreground">
                Secret values are sanitized by default before distribution. Keep
                this enabled unless you intentionally need an unsanitized copy.
              </p>
              <label className="mt-3 flex items-center gap-2 text-sm">
                <Checkbox
                  checked={sanitizeSecrets}
                  onCheckedChange={(checked) =>
                    setSanitizeSecrets(checked === true)
                  }
                />
                Sanitize secrets
              </label>
            </div>

            <div className="space-y-2">
              <label className="text-sm font-medium">Targets</label>
              <Select
                value={targetMode}
                onValueChange={(value) =>
                  setTargetMode(value as "all" | "selected")
                }
              >
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="all">All active members</SelectItem>
                  <SelectItem value="selected">
                    Selected active members
                  </SelectItem>
                </SelectContent>
              </Select>
              <label className="flex items-center gap-2 text-sm text-muted-foreground">
                <Checkbox
                  checked={excludeSelf}
                  onCheckedChange={(checked) =>
                    setExcludeSelf(checked === true)
                  }
                />
                Exclude myself by default
              </label>
              {targetMode === "selected" ? (
                <div className="max-h-52 space-y-2 overflow-y-auto rounded-md border p-3">
                  {activeTargets.map((member) => (
                    <label
                      key={member.user_id}
                      className="flex items-center gap-2 text-sm"
                    >
                      <Checkbox
                        checked={selectedTargetIds.includes(member.user_id)}
                        onCheckedChange={(checked) =>
                          handleToggleTarget(member.user_id, checked === true)
                        }
                      />
                      {member.username || member.user_id}
                    </label>
                  ))}
                  {activeTargets.length === 0 ? (
                    <p className="text-sm text-muted-foreground">
                      No active target members.
                    </p>
                  ) : null}
                </div>
              ) : (
                <p className="text-xs text-muted-foreground">
                  {activeTargets.length} active target member(s) will receive
                  the workflow.
                </p>
              )}
            </div>
          </div>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setIsModalOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={
                !selectedFlowId ||
                isSubmitting ||
                (targetMode === "selected" && selectedTargetIds.length === 0) ||
                (targetMode === "all" && activeTargets.length === 0)
              }
              loading={isSubmitting}
              onClick={handleSubmit}
            >
              Submit Distribution
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
