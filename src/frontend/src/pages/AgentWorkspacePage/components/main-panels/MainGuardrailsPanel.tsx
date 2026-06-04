import { GuardrailsSection } from "../GuardrailsSection";
import type { WorkspaceTheme } from "../../theme";
import type { AgentWorkspaceRun } from "../../types";
import { MainPanelState } from "./shared";

export type MainGuardrailsPanelData = Pick<
  AgentWorkspaceRun,
  "guardrails" | "guardrailChecks" | "guardrailEvents"
>;

type MainGuardrailsPanelProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  data?: MainGuardrailsPanelData;
  isLoading?: boolean;
  error?: Error | null;
  onRetry?: () => void;
};

export function MainGuardrailsPanel({
  run,
  theme,
  data,
  isLoading,
  error,
  onRetry,
}: MainGuardrailsPanelProps) {
  const panelRun = data ? { ...run, ...data } : run;
  const hasData =
    panelRun.guardrailChecks.length > 0 || panelRun.guardrailEvents.length > 0;

  return (
    <MainPanelState
      title="Guardrails"
      loadingLabel="Loading guardrail checks..."
      emptyLabel="Guardrail checks will appear here when this run records safety checks."
      theme={theme}
      isLoading={isLoading}
      error={error}
      onRetry={onRetry}
      hasData={hasData}
    >
      <GuardrailsSection run={panelRun} theme={theme} />
    </MainPanelState>
  );
}
