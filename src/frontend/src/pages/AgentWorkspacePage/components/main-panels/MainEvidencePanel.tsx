import { EvidenceSection } from "../EvidenceSection";
import type { WorkspaceTheme } from "../../theme";
import type { AgentWorkspaceRun } from "../../types";
import { MainPanelState } from "./shared";

export type MainEvidencePanelData = Pick<
  AgentWorkspaceRun,
  "evidence" | "evidenceSources"
>;

type MainEvidencePanelProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainEvidencePanelData;
  isLoading?: boolean;
  error?: Error | null;
  onRetry?: () => void;
};

export function MainEvidencePanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
}: MainEvidencePanelProps) {
  const panelRun = data ? { ...run, ...data } : run;
  const hasData = panelRun.evidenceSources.length > 0;

  return (
    <MainPanelState
      title="Evidence"
      loadingLabel="Loading evidence sources..."
      emptyLabel="Evidence sources and citation context will appear here when available."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
    >
      <EvidenceSection run={panelRun} theme={theme} />
    </MainPanelState>
  );
}
