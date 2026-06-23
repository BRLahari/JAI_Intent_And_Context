import type { RefObject } from "react";
import type { WorkspaceTheme } from "../theme";

export type WorkspaceRunMenuDialogProps = {
  theme: WorkspaceTheme;
  titleInputRef: RefObject<HTMLInputElement | null>;
  draftTitle: string;
  draftPinned: boolean;
  draftScopeLocked: boolean;
  isUpdatingRun: boolean;
  onDraftTitleChange: (title: string) => void;
  onClose: () => void;
  onSave: () => void;
  onTogglePinned: () => void;
  onToggleScopeLock: () => void;
};

export function WorkspaceRunMenuDialog({
  theme,
  titleInputRef,
  draftTitle,
  draftPinned,
  draftScopeLocked,
  isUpdatingRun,
  onDraftTitleChange,
  onClose,
  onSave,
  onTogglePinned,
  onToggleScopeLock,
}: WorkspaceRunMenuDialogProps) {
  return (
    <div
      className="fixed inset-0 z-[998] flex items-center justify-center bg-black/40 px-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="workspace-run-menu-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
    >
      <div
        className="w-full max-w-[360px] rounded-xl border p-4 shadow-xl"
        style={{
          backgroundColor: theme.surface,
          borderColor: theme.panelBorder,
          color: theme.textPrimary,
        }}
      >
        <div className="flex items-center justify-between gap-3">
          <h2 id="workspace-run-menu-title" className="text-sm font-semibold">
            Run actions
          </h2>
          <button
            className="rounded-md px-2 py-1 text-xs"
            style={{ color: theme.textSecondary }}
            type="button"
            onClick={onClose}
          >
            Close
          </button>
        </div>
        <label
          className="mt-4 block text-xs font-medium"
          style={{ color: theme.textSecondary }}
          htmlFor="workspace-run-menu-title-input"
        >
          Rename run
        </label>
        <div className="mt-2 flex gap-2">
          <input
            id="workspace-run-menu-title-input"
            data-testid="workspace-run-menu-title-input"
            ref={titleInputRef}
            className="min-w-0 flex-1 rounded-md border px-3 py-2 text-sm outline-none"
            style={{
              backgroundColor: theme.pageBg,
              borderColor: theme.panelBorder,
              color: theme.textPrimary,
            }}
            value={draftTitle}
            onChange={(event) => onDraftTitleChange(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                onSave();
                return;
              }

              if (event.key === "Escape") {
                event.preventDefault();
                onClose();
              }
            }}
          />
          <button
            data-testid="workspace-run-menu-save"
            className="rounded-md border px-3 py-2 text-xs font-medium"
            style={{
              borderColor: theme.panelBorder,
              color: theme.textSecondary,
              backgroundColor: theme.surfaceMuted,
            }}
            type="button"
            disabled={isUpdatingRun || !draftTitle.trim()}
            onClick={onSave}
          >
            Save
          </button>
        </div>
        <div className="mt-4 grid gap-2">
          <button
            className="rounded-md border px-3 py-2 text-left text-sm"
            style={{
              borderColor: theme.panelBorder,
              color: theme.textSecondary,
              backgroundColor: theme.pageBg,
            }}
            type="button"
            disabled={isUpdatingRun}
            onClick={onTogglePinned}
          >
            {draftPinned ? "Unpin run" : "Pin run"}
          </button>
          <button
            className="rounded-md border px-3 py-2 text-left text-sm"
            style={{
              borderColor: theme.panelBorder,
              color: theme.textSecondary,
              backgroundColor: theme.pageBg,
            }}
            type="button"
            disabled={isUpdatingRun}
            onClick={onToggleScopeLock}
          >
            {draftScopeLocked ? "Unlock scope" : "Lock scope"}
          </button>
        </div>
      </div>
    </div>
  );
}
