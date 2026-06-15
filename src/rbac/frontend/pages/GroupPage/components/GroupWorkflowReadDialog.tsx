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
  useGetGroupWorkflow,
  useGetGroupWorkflowHistory,
  useGetGroupWorkflowLogs,
  useGetGroupWorkflowMessages,
} from "@/controllers/API/queries/rbac";
import type { GroupWorkflowListItem } from "../../../types";

export type GroupWorkflowReadAction =
  | "detail"
  | "messages"
  | "logs"
  | "history";

type QueryState<T> = {
  data?: T;
  isLoading?: boolean;
  isPending?: boolean;
  isError?: boolean;
  error?: unknown;
};

type GroupWorkflowReadDialogProps = {
  groupId: string;
  workflow: GroupWorkflowListItem | null;
  action: GroupWorkflowReadAction | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
};

type ReadQueryProps = {
  groupId: string;
  flowId: string;
  enabled: boolean;
};

const ACTION_LABELS: Record<GroupWorkflowReadAction, string> = {
  detail: "Detail",
  messages: "Messages",
  logs: "Logs",
  history: "History",
};

const QUERY_OPTIONS = {
  retry: false,
  refetchOnWindowFocus: false,
  throwOnError: false,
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
  if (error instanceof Error) return error.message;
  return "Unable to load workflow data.";
};

function QueryResult({ query }: { query: QueryState<unknown> }) {
  const isLoading = query.isLoading || query.isPending;
  const hasData = query.data !== undefined && query.data !== null;

  if (isLoading) return <p>Loading workflow data…</p>;
  if (query.isError) return <p role="alert">{getErrorMessage(query.error)}</p>;
  if (!hasData) return <p>No workflow data returned.</p>;

  return (
    <pre className="max-h-96 overflow-auto rounded-md bg-muted p-3 text-xs">
      {JSON.stringify(query.data, null, 2)}
    </pre>
  );
}

function DetailQuery(props: ReadQueryProps) {
  const query = useGetGroupWorkflow(
    { groupId: props.groupId, flowId: props.flowId },
    { ...QUERY_OPTIONS, enabled: props.enabled },
  ) as QueryState<unknown>;
  return <QueryResult query={query} />;
}

function MessagesQuery(props: ReadQueryProps) {
  const query = useGetGroupWorkflowMessages(
    { groupId: props.groupId, flowId: props.flowId },
    { ...QUERY_OPTIONS, enabled: props.enabled },
  ) as QueryState<unknown>;
  return <QueryResult query={query} />;
}

function LogsQuery(props: ReadQueryProps) {
  const query = useGetGroupWorkflowLogs(
    { groupId: props.groupId, flowId: props.flowId },
    { ...QUERY_OPTIONS, enabled: props.enabled },
  ) as QueryState<unknown>;
  return <QueryResult query={query} />;
}

function HistoryQuery(props: ReadQueryProps) {
  const query = useGetGroupWorkflowHistory(
    { groupId: props.groupId, flowId: props.flowId },
    { ...QUERY_OPTIONS, enabled: props.enabled },
  ) as QueryState<unknown>;
  return <QueryResult query={query} />;
}

function ReadQuery({
  action,
  ...props
}: ReadQueryProps & { action: GroupWorkflowReadAction }) {
  if (action === "messages") return <MessagesQuery {...props} />;
  if (action === "logs") return <LogsQuery {...props} />;
  if (action === "history") return <HistoryQuery {...props} />;
  return <DetailQuery {...props} />;
}

export function GroupWorkflowReadDialog({
  groupId,
  workflow,
  action,
  open,
  onOpenChange,
}: GroupWorkflowReadDialogProps) {
  const flowId = workflow?.workflow.id ?? "";
  const enabled = open && Boolean(groupId && flowId && action);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{workflow?.workflow.name ?? "Workflow"}</DialogTitle>
          <DialogDescription>Read-only administrative view</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <dl className="grid gap-2 text-sm">
            <div>
              <dt className="font-medium">Owner</dt>
              <dd>
                {workflow?.owner.owner_username ||
                  workflow?.owner.owner_id ||
                  "—"}
              </dd>
            </div>
            <div>
              <dt className="font-medium">Action</dt>
              <dd>{action ? ACTION_LABELS[action] : "—"}</dd>
            </div>
          </dl>
          {action ? (
            <ReadQuery
              key={action}
              action={action}
              groupId={groupId}
              flowId={flowId}
              enabled={enabled}
            />
          ) : (
            <p>No workflow data returned.</p>
          )}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={() => onOpenChange(false)}>
            Close
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
