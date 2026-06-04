import { MemorySection } from "../MemorySection";
import type { WorkspaceTheme } from "../../theme";
import type { AgentWorkspaceRun } from "../../types";
import { MainPanelState } from "./shared";

export type MainMemoryPanelData = Pick<AgentWorkspaceRun, "memoryLedger">;

type MainMemoryPanelProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainMemoryPanelData;
  isLoading?: boolean;
  error?: Error | null;
  onRetry?: () => void;
};

export function MainMemoryPanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
}: MainMemoryPanelProps) {
  const panelRun = data ? { ...run, ...data } : run;
  const hasData = panelRun.memoryLedger.length > 0;

  return (
    <MainPanelState
      title="Memory"
      loadingLabel="Loading memory ledger..."
      emptyLabel="Memory writes will appear here when this run records retained context."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
    >
      <MemorySection run={panelRun} theme={theme} />
    </MainPanelState>
  );
}
