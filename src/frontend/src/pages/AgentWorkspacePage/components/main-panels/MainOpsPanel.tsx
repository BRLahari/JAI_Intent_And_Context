import { OpsSection } from "../OpsSection";
import type { WorkspaceTheme } from "../../theme";
import type { AgentWorkspaceRun } from "../../types";
import { MainPanelState } from "./shared";

export type MainOpsPanelData = Pick<
  AgentWorkspaceRun,
  "metrics" | "opsEvalMetrics" | "latencySamples"
>;

type MainOpsPanelProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainOpsPanelData;
  isLoading?: boolean;
  error?: Error | null;
  onRetry?: () => void;
};

export function MainOpsPanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
}: MainOpsPanelProps) {
  const panelRun = data ? { ...run, ...data } : run;
  const hasData =
    panelRun.opsEvalMetrics.length > 0 || panelRun.latencySamples.length > 0;

  return (
    <MainPanelState
      title="Ops"
      loadingLabel="Loading operational signals..."
      emptyLabel="Runtime and operational signals will appear here when available."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
    >
      <OpsSection run={panelRun} theme={theme} />
    </MainPanelState>
  );
}
