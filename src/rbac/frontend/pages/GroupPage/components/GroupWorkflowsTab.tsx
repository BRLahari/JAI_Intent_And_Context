import { useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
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
  useAssignGroupWorkflow,
  useDistributeGroupWorkflow,
  useGetGroupWorkflows,
  useGetReceivedWorkflowMarkers,
} from "@/controllers/API/queries/rbac";
import useAlertStore from "@/stores/alertStore";
import useAuthStore from "@/stores/authStore";
import type { FlowType, PaginatedFlowsType } from "@/types/flow";
import type {
  Distribution,
  GroupWorkflowListItem,
  WorkflowDistributionRequest,
} from "../../../types";
import { EmptyState } from "./EmptyState";
import {
  type GroupWorkflowReadAction,
  GroupWorkflowReadDialog,
} from "./GroupWorkflowReadDialog";
import { formatDate } from "./utils";

type GroupWorkflowsTabProps = { groupId: string };
type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
  error?: unknown;
};
type MutationState<_TData, TVariables = void> = {
  mutate: (
    variables: TVariables,
    options?: { onSuccess?: () => void; onError?: (error: unknown) => void },
  ) => void;
  isPending?: boolean;
};

const getFlowId = (item: GroupWorkflowListItem) => item.workflow.id;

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
  return "You do not have permission to read workflows in this group.";
};

function WorkflowActionButtons({
  canDistribute,
  flowId,
  groupId,
  workflowName,
  onReadAction,
}: {
  canDistribute: boolean;
  flowId: string;
  groupId: string;
  workflowName: string;
  onReadAction: (action: GroupWorkflowReadAction) => void;
}) {
  const setSuccessData = useAlertStore((state) => state.setSuccessData);
  const setErrorData = useAlertStore((state) => state.setErrorData);
  const { mutate: distributeWorkflow, isPending: isDistributing } =
    useDistributeGroupWorkflow({
      groupId,
      flowId,
    }) as MutationState<Distribution, WorkflowDistributionRequest>;

  const handleDistribute = () => {
    distributeWorkflow(
      { target_user_ids: undefined, mode: "COPY" },
      {
        onSuccess: () =>
          setSuccessData({ title: "Workflow distribution started" }),
        onError: (error) =>
          setErrorData({
            title: "Unable to distribute workflow",
            list: [getErrorMessage(error)],
          }),
      },
    );
  };

  return (
    <div className="flex flex-wrap gap-2">
      <Button
        size="xs"
        variant="ghost"
        aria-label={`View ${workflowName} detail`}
        onClick={() => onReadAction("detail")}
      >
        Detail
      </Button>
      <Button
        size="xs"
        variant="ghost"
        aria-label={`View ${workflowName} messages`}
        onClick={() => onReadAction("messages")}
      >
        Messages
      </Button>
      <Button
        size="xs"
        variant="ghost"
        aria-label={`View ${workflowName} logs`}
        onClick={() => onReadAction("logs")}
      >
        Logs
      </Button>
      <Button
        size="xs"
        variant="ghost"
        aria-label={`View ${workflowName} history`}
        onClick={() => onReadAction("history")}
      >
        History
      </Button>
      {canDistribute ? (
        <Button
          size="xs"
          variant="primary"
          disabled={isDistributing}
          loading={isDistributing}
          onClick={handleDistribute}
        >
          Distribute
        </Button>
      ) : null}
    </div>
  );
}

export function GroupWorkflowsTab({ groupId }: GroupWorkflowsTabProps) {
  const currentUserId = useAuthStore((state) => state.userData?.id);
  const isSuperuser = useAuthStore((state) =>
    Boolean(state.userData?.is_superuser ?? state.isAdmin),
  );
  const setSuccessData = useAlertStore((state) => state.setSuccessData);
  const setErrorData = useAlertStore((state) => state.setErrorData);
  const [assignDialogOpen, setAssignDialogOpen] = useState(false);
  const [selectedAssignFlowId, setSelectedAssignFlowId] = useState("");
  const [selectedReadWorkflow, setSelectedReadWorkflow] =
    useState<GroupWorkflowListItem | null>(null);
  const [selectedReadAction, setSelectedReadAction] =
    useState<GroupWorkflowReadAction | null>(null);

  const { data, error, isLoading, isPending, isError } = useGetGroupWorkflows({
    groupId,
  }) as QueryState<GroupWorkflowListItem[]>;
  const { data: receivedMarkers } =
    useGetReceivedWorkflowMarkers() as QueryState<Record<string, unknown>>;
  const { data: allFlowsData } = useGetRefreshFlowsQuery(
    { get_all: true },
    { enabled: assignDialogOpen },
  ) as QueryState<FlowType[] | PaginatedFlowsType>;
  const { mutate: assignWorkflow, isPending: isAssigning } =
    useAssignGroupWorkflow({
      groupId,
      flowId: selectedAssignFlowId,
    }) as MutationState<unknown, undefined>;

  const workflows = data ?? [];
  const assignedFlowIds = useMemo(
    () => new Set(workflows.map(getFlowId)),
    [workflows],
  );
  const ownAssignableFlows = useMemo(() => {
    return getFlows(allFlowsData).filter((flow) => {
      const isOwn =
        isSuperuser || !flow.user_id || flow.user_id === currentUserId;
      return isOwn && !assignedFlowIds.has(flow.id);
    });
  }, [allFlowsData, assignedFlowIds, currentUserId, isSuperuser]);

  const handleReadDialogOpenChange = (nextOpen: boolean) => {
    if (!nextOpen) {
      setSelectedReadAction(null);
      setSelectedReadWorkflow(null);
    }
  };

  const handleAssign = () => {
    if (!selectedAssignFlowId) return;
    assignWorkflow(undefined, {
      onSuccess: () => {
        setAssignDialogOpen(false);
        setSelectedAssignFlowId("");
        setSuccessData({ title: "Workflow assigned" });
      },
      onError: (error) =>
        setErrorData({
          title: "Unable to assign workflow",
          list: [getErrorMessage(error)],
        }),
    });
  };

  if (isError) {
    return (
      <EmptyState
        title="Unable to load workflows"
        description={getErrorMessage(error)}
      />
    );
  }
  if (isLoading || isPending) return <EmptyState title="Loading workflows…" />;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between rounded-md border bg-background p-4">
        <div>
          <h3 className="font-semibold">Assigned workflows</h3>
          <p className="text-sm text-muted-foreground">
            Detail, messages, logs, and history actions are available for listed
            workflows. Edit, run, and delete actions are intentionally not shown
            for workflows owned by another user.
          </p>
        </div>
        <Button variant="primary" onClick={() => setAssignDialogOpen(true)}>
          Assign Workflow
        </Button>
      </div>

      {workflows.length === 0 ? (
        <EmptyState
          title="No workflows"
          description="No workflows are assigned to this group."
        />
      ) : (
        <div className="overflow-auto rounded-md border bg-background">
          <Table>
            <TableHeader className="bg-muted">
              <TableRow>
                <TableHead>Workflow Name</TableHead>
                <TableHead>Owner</TableHead>
                <TableHead>Project</TableHead>
                <TableHead>Assigned At</TableHead>
                <TableHead>Received?</TableHead>
                <TableHead>Updated At</TableHead>
                <TableHead>Actions</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {workflows.map((item) => {
                const flowId = getFlowId(item);
                const ownerId = item.owner.owner_id;
                const isOwnWorkflow =
                  isSuperuser || !ownerId || ownerId === currentUserId;
                const canDistributeOwnWorkflow =
                  isOwnWorkflow && item.can_distribute === true;
                const received =
                  item.received ||
                  Boolean(item.received_marker) ||
                  Boolean(receivedMarkers?.[flowId]);
                return (
                  <TableRow key={flowId}>
                    <TableCell className="font-medium">
                      {item.workflow.name}
                    </TableCell>
                    <TableCell>
                      {item.owner.owner_username || ownerId || "—"}
                    </TableCell>
                    <TableCell>
                      {item.workflow.project_id ||
                        item.workflow.folder_id ||
                        "—"}
                    </TableCell>
                    <TableCell>
                      {formatDate(item.assignment.assigned_at)}
                    </TableCell>
                    <TableCell>{received ? "Yes" : "No"}</TableCell>
                    <TableCell>
                      {formatDate(item.workflow.updated_at)}
                    </TableCell>
                    <TableCell>
                      <WorkflowActionButtons
                        canDistribute={canDistributeOwnWorkflow}
                        flowId={flowId}
                        groupId={groupId}
                        workflowName={item.workflow.name}
                        onReadAction={(action) => {
                          setSelectedReadWorkflow(item);
                          setSelectedReadAction(action);
                        }}
                      />
                    </TableCell>
                  </TableRow>
                );
              })}
            </TableBody>
          </Table>
        </div>
      )}

      <GroupWorkflowReadDialog
        groupId={groupId}
        workflow={selectedReadWorkflow}
        action={selectedReadAction}
        open={Boolean(selectedReadWorkflow && selectedReadAction)}
        onOpenChange={handleReadDialogOpenChange}
      />

      <Dialog open={assignDialogOpen} onOpenChange={setAssignDialogOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Assign workflow</DialogTitle>
            <DialogDescription>
              Select one of your workflows to assign to this group. Backend
              enforcement still verifies ownership and group access.
            </DialogDescription>
          </DialogHeader>
          <Select
            value={selectedAssignFlowId}
            onValueChange={setSelectedAssignFlowId}
          >
            <SelectTrigger>
              <SelectValue placeholder="Select source workflow" />
            </SelectTrigger>
            <SelectContent>
              {ownAssignableFlows.map((flow) => (
                <SelectItem key={flow.id} value={flow.id}>
                  {flow.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setAssignDialogOpen(false)}>
              Cancel
            </Button>
            <Button
              variant="primary"
              disabled={!selectedAssignFlowId || isAssigning}
              loading={isAssigning}
              onClick={handleAssign}
            >
              Assign
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  );
}
