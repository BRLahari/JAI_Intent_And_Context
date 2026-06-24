import { Download, GitBranch, MoreHorizontal } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun } from "../types";

export type WorkspaceRunExportFormat = "json" | "markdown";

export type WorkspaceRunExportResult = {
  previewSummary?: string;
};

type RunHeaderProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  onBranchRun?: () => void;
  onExportRun?: (
    format: WorkspaceRunExportFormat,
  ) => void | Promise<WorkspaceRunExportResult | void>;
  onOpenRunMenu?: () => void;
  isBranchingRun?: boolean;
  isExportingRun?: boolean;
  isUpdatingRun?: boolean;
  actionsDisabled?: boolean;
  canExport?: boolean;
  exportDisabledReason?: string;
};

export function RunHeader({
  run,
  theme,
  onBranchRun,
  onExportRun,
  onOpenRunMenu,
  isBranchingRun = false,
  isExportingRun = false,
  isUpdatingRun = false,
  actionsDisabled = false,
  canExport = true,
  exportDisabledReason = "Export is available after this session has a persisted workspace run.",
}: RunHeaderProps) {
  const [isExportMenuOpen, setIsExportMenuOpen] = useState(false);
  const [exportStatus, setExportStatus] = useState<string | null>(null);
  const exportMenuRef = useRef<HTMLDivElement>(null);
  const branchDisabled =
    actionsDisabled || isBranchingRun || isExportingRun || isUpdatingRun;
  const exportDisabled =
    !canExport ||
    actionsDisabled ||
    isExportingRun ||
    isBranchingRun ||
    isUpdatingRun;
  const moreDisabled =
    actionsDisabled || isUpdatingRun || isBranchingRun || isExportingRun;

  useEffect(() => {
    if (!isExportMenuOpen) {
      return;
    }

    const handlePointerDown = (event: MouseEvent) => {
      if (
        exportMenuRef.current &&
        !exportMenuRef.current.contains(event.target as Node)
      ) {
        setIsExportMenuOpen(false);
      }
    };

    document.addEventListener("mousedown", handlePointerDown);
    return () => document.removeEventListener("mousedown", handlePointerDown);
  }, [isExportMenuOpen]);

  const handleExportFormat = async (format: WorkspaceRunExportFormat) => {
    if (exportDisabled) {
      return;
    }

    setIsExportMenuOpen(false);
    setExportStatus(null);

    try {
      const result = await onExportRun?.(format);
      setExportStatus(
        result?.previewSummary
          ? `Export completed. ${result.previewSummary}`
          : "Export completed",
      );
    } catch (error) {
      const message = error instanceof Error ? error.message : "Try again.";
      setExportStatus(`Export failed: ${message}`);
    }
  };

  const chip = {
    backgroundColor: theme.pillBg,
    border: `1px solid ${theme.pillBorder}`,
    color: theme.textSecondary,
  };

  return (
    <header
      data-run-display-id={run.runDisplayId}
      data-run-id={run.id}
      className="flex min-w-0 flex-wrap items-center justify-between gap-2 border-b px-4 py-2"
      style={{ borderColor: theme.panelBorder }}
    >
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
        <h1
          className="max-w-full truncate text-[14px] font-semibold"
          style={{ color: theme.textPrimary }}
        >
          {run.title}
        </h1>
        <span className="rounded-full px-2 py-0.5 text-[11px]" style={chip}>
          {run.display?.runHeaderChipValues?.runId ?? run.runDisplayId}
        </span>
        <span
          className="min-w-0 max-w-full truncate rounded-full border px-2 py-0.5 text-[11px] sm:max-w-[65%]"
          style={{
            backgroundColor: theme.surfaceBlue,
            borderColor: theme.surfaceBlueBorder,
            color: theme.primaryStrong,
          }}
        >
          {run.display?.runHeaderChipValues?.path ?? run.agentPath}
        </span>
      </div>

      <div className="ml-auto flex shrink-0 items-center gap-2">
        <button
          className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[12px]"
          style={{
            borderColor: theme.panelBorder,
            color: theme.textSecondary,
            backgroundColor: theme.surface,
          }}
          aria-label="Branch workspace run"
          disabled={branchDisabled}
          onClick={() => {
            onBranchRun?.();
          }}
          type="button"
        >
          <GitBranch size={14} aria-hidden="true" />
          {isBranchingRun ? "Branching…" : "Branch"}
        </button>
        <div className="relative" ref={exportMenuRef}>
          <button
            className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-[12px] disabled:cursor-not-allowed disabled:opacity-60"
            style={{
              borderColor: theme.panelBorder,
              color: theme.textSecondary,
              backgroundColor: theme.surface,
            }}
            aria-expanded={isExportMenuOpen}
            aria-haspopup="menu"
            aria-label="Export workspace run"
            data-testid="workspace-export-button"
            disabled={exportDisabled}
            title={!canExport ? exportDisabledReason : undefined}
            onClick={() => {
              if (!exportDisabled) {
                setIsExportMenuOpen((isOpen) => !isOpen);
              }
            }}
            type="button"
          >
            <Download size={14} aria-hidden="true" />
            {isExportingRun ? "Exporting…" : "Export"}
          </button>
          {isExportMenuOpen ? (
            <div
              className="absolute right-0 z-30 mt-2 min-w-44 rounded-lg border p-1 shadow-lg"
              role="menu"
              style={{
                backgroundColor: theme.surface,
                borderColor: theme.panelBorder,
                color: theme.textSecondary,
              }}
            >
              <button
                className="block w-full rounded-md px-3 py-2 text-left text-[12px] hover:opacity-80"
                data-testid="workspace-export-json"
                role="menuitem"
                type="button"
                onClick={() => void handleExportFormat("json")}
              >
                Export JSON
              </button>
              <button
                className="block w-full rounded-md px-3 py-2 text-left text-[12px] hover:opacity-80"
                data-testid="workspace-export-markdown"
                role="menuitem"
                type="button"
                onClick={() => void handleExportFormat("markdown")}
              >
                Export Markdown
              </button>
            </div>
          ) : null}
        </div>
        {exportStatus ? (
          <span
            aria-live="polite"
            className="max-w-[260px] truncate text-[12px]"
            data-testid="workspace-export-status"
            title={exportStatus}
            style={{
              color: exportStatus.startsWith("Export failed")
                ? theme.error
                : theme.success,
            }}
          >
            {exportStatus}
          </span>
        ) : null}
        <button
          className="inline-flex items-center justify-center rounded-md border px-2.5 py-1 text-[14px] leading-none"
          style={{
            borderColor: theme.panelBorder,
            color: theme.textSecondary,
            backgroundColor: theme.surface,
          }}
          disabled={moreDisabled}
          onClick={() => {
            onOpenRunMenu?.();
          }}
          type="button"
          aria-label="Open run menu"
        >
          <MoreHorizontal size={16} aria-hidden="true" />
        </button>
      </div>
    </header>
  );
}
