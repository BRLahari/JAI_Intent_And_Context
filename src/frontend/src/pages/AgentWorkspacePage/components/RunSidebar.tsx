import {
  type Ref,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { JaiLogo } from "@/components/jai/JaiLogo";
import CustomAccountMenu from "@/customization/components/custom-AccountMenu";
import {
  orderWorkspaceSessionsWithDefaultFirst,
  shouldIncludeWorkspaceSessionByFilter,
} from "@/features/agent-workspace/utils/workspaceSessionMappers";
import { DEFAULT_SIDEBAR_WIDTH } from "../constants";
import type { WorkspaceTheme } from "../theme";
import type {
  AgentWorkspaceRun,
  RunFilter,
  RunGroup,
  RunListItem,
  RunStatus,
  WorkspaceSessionGroup,
  WorkspaceSidebarSessionItem,
} from "../types";

const FILTERS: { label: string; value: RunFilter }[] = [
  { label: "All", value: "all" },
  { label: "Active", value: "active" },
  { label: "Pending", value: "pending" },
  { label: "Failed", value: "failed" },
];

const statusColor = (status: RunStatus, theme: WorkspaceTheme) => {
  switch (status) {
    case "RUNNING":
      return theme.primaryStrong;
    case "PENDING":
    case "BLOCKED":
      return theme.warning;
    case "FAILED":
      return theme.error;
    case "COMPLETED":
    default:
      return theme.success;
  }
};

const shouldIncludeRunByFilter = (
  status: RunStatus,
  filter: RunFilter,
): boolean => {
  if (filter === "all") {
    return true;
  }

  switch (filter) {
    case "active":
      return status === "RUNNING";
    case "pending":
      return status === "PENDING" || status === "BLOCKED";
    case "failed":
      return status === "FAILED";
    default:
      return false;
  }
};

type RunSidebarProps = {
  run: AgentWorkspaceRun;
  theme: WorkspaceTheme;
  runGroups?: RunGroup[];
  sessionGroups?: WorkspaceSessionGroup[];
  selectedSessionId?: string;
  onSelectSession?: (sessionId: string) => void;
  onRenameSession?: (sessionId: string, title: string) => void | Promise<void>;
  onDeleteSession?: (sessionId: string) => void | Promise<void>;
  selectedRunId?: string;
  onSelectRun?: (runId: string) => void;
  onCreateRun?: () => void;
  isCreatingRun?: boolean;
  isLoadingSessions?: boolean;
  hasMoreSessions?: boolean;
  isLoadingMoreSessions?: boolean;
  onLoadMoreSessions?: () => void;
  sessionsError?: string | null;
  onRetrySessions?: () => void;
  isLocalOnly?: boolean;
  forceNoMatchingSessions?: boolean;
  useExternalSessionFiltering?: boolean;
  onSearchChange?: (query: string) => void;
  onFilterChange?: (filter: RunFilter) => void;
  width?: number;
  searchInputRef?: Ref<HTMLInputElement>;
};

const DEFAULT_SELECTED_ID = "q3-revenue-analysis";

const isMacLikePlatform = () =>
  typeof navigator !== "undefined" &&
  /Mac|iPhone|iPad|iPod/i.test(navigator.platform);

const getSessionRowDiscriminator = (item: WorkspaceSidebarSessionItem) =>
  (item.runId ?? item.id).slice(-8).toUpperCase();

const isMissingAgentName = (value?: string) =>
  !value || value.trim() === "—" || value.trim() === "--";

const formatSessionMeta = (agentName: string | undefined, timeLabel: string) =>
  isMissingAgentName(agentName) ? timeLabel : `${agentName} · ${timeLabel}`;

export function RunSidebar({
  run,
  theme,
  runGroups,
  sessionGroups,
  selectedSessionId,
  onSelectSession,
  onRenameSession,
  onDeleteSession,
  selectedRunId,
  onSelectRun,
  onCreateRun,
  isCreatingRun = false,
  isLoadingSessions = false,
  hasMoreSessions = false,
  isLoadingMoreSessions = false,
  onLoadMoreSessions,
  sessionsError = null,
  onRetrySessions,
  isLocalOnly = false,
  forceNoMatchingSessions = false,
  useExternalSessionFiltering = false,
  onSearchChange,
  onFilterChange,
  width,
  searchInputRef,
}: RunSidebarProps) {
  void run;
  const [query, setQuery] = useState("");
  const [activeFilter, setActiveFilter] = useState<RunFilter>("all");
  const [internalSelectedRunId, setInternalSelectedRunId] =
    useState(DEFAULT_SELECTED_ID);
  const [renamingSessionId, setRenamingSessionId] = useState<string>();
  const [draftSessionTitle, setDraftSessionTitle] = useState("");
  const renameInputRef = useRef<HTMLInputElement | null>(null);
  const selectedRenameSessionIdRef = useRef<string | undefined>();
  const setSearchInputRef = useCallback(
    (element: HTMLInputElement | null) => {
      if (typeof searchInputRef === "function") {
        searchInputRef(element);
        return;
      }

      if (searchInputRef) {
        searchInputRef.current = element;
      }
    },
    [searchInputRef],
  );

  const currentSelectedRunId = selectedRunId ?? internalSelectedRunId;
  const usesSessionGroups = sessionGroups !== undefined;
  const groups = runGroups ?? [];
  const shortcutHint = isMacLikePlatform() ? "⌘K" : "Ctrl+K";

  const filteredSessionGroups = useMemo(() => {
    if (useExternalSessionFiltering) {
      return sessionGroups ?? [];
    }

    const normalizedQuery = query.trim().toLowerCase();
    const hasQuery = normalizedQuery.length > 0;

    return (sessionGroups ?? [])
      .map((group) => {
        const sessions = group.sessions.filter((item) => {
          const queryMatch =
            !hasQuery ||
            item.title.toLowerCase().includes(normalizedQuery) ||
            item.agentName.toLowerCase().includes(normalizedQuery);

          const filterMatch = shouldIncludeWorkspaceSessionByFilter(
            item,
            activeFilter,
          );

          return filterMatch && queryMatch;
        });

        return {
          ...group,
          sessions: orderWorkspaceSessionsWithDefaultFirst(sessions),
        };
      })
      .filter((group) => group.sessions.length > 0);
  }, [activeFilter, query, sessionGroups, useExternalSessionFiltering]);

  const hasActiveSessionSearchOrFilter =
    query.trim().length > 0 || activeFilter !== "all";
  const allSessionCount = (sessionGroups ?? []).reduce(
    (count, group) => count + group.sessions.length,
    0,
  );
  const filteredSessionCount = filteredSessionGroups.reduce(
    (count, group) => count + group.sessions.length,
    0,
  );
  const hasOnlyDefaultSession =
    allSessionCount === 1 &&
    (sessionGroups ?? []).some((group) =>
      group.sessions.some((session) => session.isDefault),
    );
  const showNoMatchingSessions =
    !isLoadingSessions &&
    !sessionsError &&
    filteredSessionCount === 0 &&
    (hasActiveSessionSearchOrFilter || forceNoMatchingSessions);

  useEffect(() => {
    if (
      renamingSessionId &&
      !(sessionGroups ?? []).some((group) =>
        group.sessions.some((item) => item.id === renamingSessionId),
      )
    ) {
      cancelRenameSession();
    }
  }, [renamingSessionId, sessionGroups]);

  useLayoutEffect(() => {
    if (!renamingSessionId || !renameInputRef.current) {
      return;
    }

    const input = renameInputRef.current;
    input.focus();

    const frameId = requestAnimationFrame(() => {
      if (selectedRenameSessionIdRef.current !== renamingSessionId) {
        input.select();
        selectedRenameSessionIdRef.current = renamingSessionId;
      }
    });

    return () => cancelAnimationFrame(frameId);
  }, [renamingSessionId]);

  const filteredGroups = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase();

    return groups
      .map((group) => {
        const runs = group.runs.filter((item) => {
          const filterMatch = shouldIncludeRunByFilter(
            item.status,
            activeFilter,
          );
          const queryMatch =
            normalizedQuery.length === 0 ||
            item.title.toLowerCase().includes(normalizedQuery) ||
            item.agentName.toLowerCase().includes(normalizedQuery);

          return filterMatch && queryMatch;
        });

        return { ...group, runs };
      })
      .filter((group) => group.runs.length > 0);
  }, [activeFilter, groups, query]);

  const selectRun = (runId: string) => {
    if (onSelectRun) {
      onSelectRun(runId);
      return;
    }

    // Without a parent handler, keep selection local for fixture/story usage.
    setInternalSelectedRunId(runId);
  };

  const selectSession = (item: WorkspaceSidebarSessionItem) => {
    onSelectSession?.(item.id);

    if (item.runId) {
      onSelectRun?.(item.runId);
    }
  };

  const startRenameSession = (item: WorkspaceSidebarSessionItem) => {
    setRenamingSessionId(item.id);
    setDraftSessionTitle(item.title);
  };

  const cancelRenameSession = () => {
    selectedRenameSessionIdRef.current = undefined;
    setRenamingSessionId(undefined);
    setDraftSessionTitle("");
  };

  const submitRenameSession = async (item: WorkspaceSidebarSessionItem) => {
    const nextTitle = draftSessionTitle.trim();
    if (!nextTitle || nextTitle === item.title) {
      cancelRenameSession();
      return;
    }

    try {
      await onRenameSession?.(item.id, nextTitle);
    } catch {
      // Rename mutation/error ownership stays with the parent callback.
    } finally {
      cancelRenameSession();
    }
  };

  const deleteSession = (item: WorkspaceSidebarSessionItem) => {
    void onDeleteSession?.(item.id);
  };

  const createRun = () => {
    if (onCreateRun) {
      onCreateRun();
      return;
    }

    // Without a parent handler, RunSidebar cannot create the page-owned local shell.
  };

  const updateQuery = (nextQuery: string) => {
    setQuery(nextQuery);

    if (onSearchChange) {
      onSearchChange(nextQuery);
      return;
    }

    // Without a parent handler, RunSidebar keeps search local for ephemeral sessions.
  };

  const updateFilter = (filter: RunFilter) => {
    setActiveFilter(filter);

    if (onFilterChange) {
      onFilterChange(filter);
      return;
    }

    // Without a parent handler, RunSidebar keeps status filtering local for ephemeral sessions.
  };

  return (
    <aside
      className="flex h-full min-h-0 min-w-0 shrink-0 flex-col"
      style={{
        backgroundColor: theme.panelBg,
        borderRight: `1px solid ${theme.panelBorder}`,
        width: width ?? DEFAULT_SIDEBAR_WIDTH,
        maxWidth: "100%",
      }}
    >
      <div
        className="border-b px-4 py-2"
        style={{ borderColor: theme.panelBorder }}
      >
        <JaiLogo className="h-11 w-full" />
      </div>
      <div className="px-4 pt-3">
        <button
          aria-label="Create new run"
          data-testid="workspace-new-run-button"
          className="h-11 w-full rounded-[8px] text-[13px] font-semibold"
          disabled={isCreatingRun}
          onClick={createRun}
          style={{
            backgroundColor: theme.primary,
            color: theme.surface,
            opacity: isCreatingRun ? 0.72 : 1,
          }}
          type="button"
        >
          + New run
        </button>
      </div>
      <div className="px-4 pt-3">
        <div
          className="flex h-[34px] items-center rounded-[8px] border px-2"
          style={{
            backgroundColor: theme.surfaceMuted,
            borderColor: theme.panelBorder,
          }}
        >
          <input
            aria-label="Search runs, agents"
            data-testid="run-sidebar-search-input"
            className="w-full bg-transparent text-[13px] outline-none placeholder:text-inherit"
            onChange={(event) => updateQuery(event.target.value)}
            placeholder="Search runs, agents..."
            ref={setSearchInputRef}
            style={{ color: theme.textTertiary }}
            type="text"
            value={query}
          />
          <span
            className="ml-2 shrink-0 whitespace-nowrap rounded border px-1.5 py-0.5 text-[10px]"
            style={{ color: theme.textMuted, borderColor: theme.panelBorder }}
          >
            {shortcutHint}
          </span>
        </div>
      </div>
      <div className="px-4 pt-3 text-xs">
        <div
          className="hide-scrollbar overflow-x-auto"
          data-testid="run-sidebar-filters"
          role="tablist"
        >
          <div className="flex flex-nowrap gap-[6px]">
            {FILTERS.map((filter) => (
              <button
                key={filter.value}
                aria-pressed={activeFilter === filter.value}
                aria-selected={activeFilter === filter.value}
                role="tab"
                className="h-[30px] shrink-0 rounded px-2.5 text-[12px]"
                onClick={() => updateFilter(filter.value)}
                style={{
                  backgroundColor:
                    activeFilter === filter.value
                      ? theme.activePanelBg
                      : "transparent",
                  border: `1px solid ${activeFilter === filter.value ? theme.activePanelBorder : "transparent"}`,
                  color:
                    activeFilter === filter.value
                      ? theme.textPrimary
                      : theme.textTertiary,
                }}
                type="button"
              >
                {filter.label}
              </button>
            ))}
          </div>
        </div>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pt-4">
        {usesSessionGroups ? (
          <>
            {isLoadingSessions ? (
              <div
                className="mb-3 rounded-[8px] border px-2.5 py-2 text-[12px]"
                style={{
                  backgroundColor: theme.surfaceMuted,
                  borderColor: theme.panelBorder,
                  color: theme.textSecondary,
                }}
              >
                Loading sessions...
              </div>
            ) : null}
            {sessionsError && !isLocalOnly ? (
              <div
                className="mb-3 rounded-[8px] border px-2.5 py-2 text-[12px]"
                style={{
                  backgroundColor: theme.surfaceMuted,
                  borderColor: theme.panelBorder,
                  color: theme.textSecondary,
                }}
              >
                <div
                  className="font-semibold"
                  style={{ color: theme.textPrimary }}
                >
                  Could not load sessions
                </div>
                <button
                  className="mt-2 h-7 rounded border px-2 text-[12px] font-semibold"
                  onClick={onRetrySessions}
                  style={{
                    borderColor: theme.panelBorder,
                    color: theme.textSecondary,
                  }}
                  type="button"
                >
                  Retry
                </button>
              </div>
            ) : null}
            {showNoMatchingSessions ? (
              <div
                className="rounded-[8px] border px-2.5 py-2 text-[12px]"
                style={{
                  backgroundColor: theme.surfaceMuted,
                  borderColor: theme.panelBorder,
                  color: theme.textMuted,
                }}
              >
                No sessions match the current search or filter.
              </div>
            ) : null}
            {filteredSessionGroups.map((group) => (
              <section key={group.label} className="mb-5">
                <h3
                  className="mb-2 text-[10px] font-semibold uppercase tracking-[0.08em]"
                  style={{ color: theme.textSecondary }}
                >
                  {group.label}
                </h3>
                <ul className="space-y-1.5">
                  {group.sessions.map((item) => {
                    const selected = selectedSessionId === item.id;
                    const isRenaming = renamingSessionId === item.id;
                    const shortId = getSessionRowDiscriminator(item);
                    const canRename = !item.isDefault;
                    const deleteSessionLabel = item.isDefault
                      ? `Clear default session ${shortId}`
                      : `Delete session ${item.title} ${shortId}`;

                    return (
                      <li key={item.id}>
                        <div
                          className="group flex w-full items-start gap-1 rounded-[8px] border px-2 py-2"
                          data-session-id={item.id}
                          style={{
                            backgroundColor: selected
                              ? theme.activePanelBg
                              : "transparent",
                            borderColor: selected
                              ? theme.activePanelBorder
                              : "transparent",
                          }}
                        >
                          {isRenaming ? (
                            <div className="flex min-w-0 flex-1 items-start gap-2 text-left">
                              <span
                                className="mt-[4px] h-[7px] w-[7px] shrink-0 rounded-full"
                                style={{
                                  backgroundColor: statusColor(
                                    item.status,
                                    theme,
                                  ),
                                }}
                              />
                              <span className="min-w-0 flex-1">
                                <input
                                  aria-label={`Session title for ${item.title}`}
                                  data-session-id={item.id}
                                  data-testid="workspace-session-rename-input"
                                  className="block h-6 w-full rounded border bg-transparent px-1 text-[13px] font-semibold outline-none"
                                  onChange={(event) =>
                                    setDraftSessionTitle(event.target.value)
                                  }
                                  onKeyDown={(event) => {
                                    if (event.key === "Enter") {
                                      event.preventDefault();
                                      void submitRenameSession(item);
                                    }
                                    if (event.key === "Escape") {
                                      event.preventDefault();
                                      cancelRenameSession();
                                    }
                                  }}
                                  style={{
                                    borderColor: theme.panelBorder,
                                    color: theme.textPrimary,
                                  }}
                                  ref={renameInputRef}
                                  type="text"
                                  value={draftSessionTitle}
                                />
                                <span
                                  className="block truncate text-[11px]"
                                  style={{ color: theme.textSecondary }}
                                >
                                  {formatSessionMeta(
                                    item.agentName,
                                    item.timeLabel,
                                  )}
                                </span>
                              </span>
                            </div>
                          ) : (
                            <button
                              className="flex min-w-0 flex-1 items-start gap-2 text-left"
                              aria-current={selected ? "true" : undefined}
                              data-run-id={item.runId}
                              data-run-display-id={item.runDisplayId}
                              data-session-id={item.id}
                              data-testid="workspace-session-item"
                              onClick={() => selectSession(item)}
                              type="button"
                            >
                              <span
                                className="mt-[4px] h-[7px] w-[7px] shrink-0 rounded-full"
                                style={{
                                  backgroundColor: statusColor(
                                    item.status,
                                    theme,
                                  ),
                                }}
                              />
                              <span className="min-w-0 flex-1">
                                <span
                                  className="block truncate text-[13px] font-semibold"
                                  style={{ color: theme.textPrimary }}
                                >
                                  {item.title}
                                </span>
                                <span
                                  className="block truncate text-[11px]"
                                  style={{ color: theme.textSecondary }}
                                >
                                  {formatSessionMeta(
                                    item.agentName,
                                    item.timeLabel,
                                  )}
                                </span>
                              </span>
                            </button>
                          )}
                          <span
                            className={`flex shrink-0 items-center gap-1 transition-opacity ${
                              selected || isRenaming
                                ? "opacity-100"
                                : "opacity-0 group-hover:opacity-100 group-focus-within:opacity-100"
                            }`}
                          >
                            {isRenaming ? (
                              <>
                                <button
                                  aria-label={`Save session ${item.title} ${shortId}`}
                                  className="h-6 w-6 rounded text-[12px]"
                                  data-session-id={item.id}
                                  onClick={() => void submitRenameSession(item)}
                                  style={{ color: theme.textSecondary }}
                                  type="button"
                                >
                                  ✓
                                </button>
                                <button
                                  aria-label={`Cancel rename session ${item.title} ${shortId}`}
                                  className="h-6 w-6 rounded text-[12px]"
                                  data-session-id={item.id}
                                  onClick={cancelRenameSession}
                                  style={{ color: theme.textSecondary }}
                                  type="button"
                                >
                                  ×
                                </button>
                              </>
                            ) : (
                              <>
                                {canRename ? (
                                  <button
                                    aria-label={`Rename session ${item.title} ${shortId}`}
                                    className="h-6 w-6 rounded text-[12px]"
                                    data-session-id={item.id}
                                    onClick={() => startRenameSession(item)}
                                    style={{ color: theme.textSecondary }}
                                    type="button"
                                  >
                                    ✎
                                  </button>
                                ) : null}
                                <button
                                  aria-label={deleteSessionLabel}
                                  className="h-6 w-6 rounded text-[12px]"
                                  data-session-id={item.id}
                                  onClick={() => deleteSession(item)}
                                  style={{ color: theme.textSecondary }}
                                  title={
                                    item.isDefault
                                      ? "Clear default session"
                                      : `Delete session ${item.title}`
                                  }
                                  type="button"
                                >
                                  ×
                                </button>
                              </>
                            )}
                          </span>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              </section>
            ))}
            {hasMoreSessions && !sessionsError ? (
              <button
                className="mt-2 h-8 w-full rounded border px-2 text-[12px] font-semibold"
                disabled={isLoadingMoreSessions}
                onClick={() => void onLoadMoreSessions?.()}
                style={{
                  borderColor: theme.panelBorder,
                  color: theme.textSecondary,
                  opacity: isLoadingMoreSessions ? 0.72 : 1,
                }}
                type="button"
              >
                {isLoadingMoreSessions ? "Loading more..." : "Load more"}
              </button>
            ) : null}
            {hasOnlyDefaultSession && !hasActiveSessionSearchOrFilter ? (
              <div
                className="mt-2 rounded-[8px] border px-2.5 py-2 text-[12px]"
                style={{
                  backgroundColor: theme.surfaceMuted,
                  borderColor: theme.panelBorder,
                  color: theme.textMuted,
                }}
              >
                Start a run to see it here.
              </div>
            ) : null}
            {isLocalOnly ? (
              <div
                className="mt-2 rounded-[8px] border px-2.5 py-2 text-[12px]"
                style={{
                  backgroundColor: theme.surfaceMuted,
                  borderColor: theme.panelBorder,
                  color: theme.textMuted,
                }}
              >
                Sign in to persist workspace runs.
              </div>
            ) : null}
          </>
        ) : filteredGroups.length === 0 ? (
          <div
            className="rounded-[8px] border px-2.5 py-2 text-[12px]"
            style={{
              backgroundColor: theme.surfaceMuted,
              borderColor: theme.panelBorder,
              color: theme.textMuted,
            }}
          >
            {hasActiveSessionSearchOrFilter
              ? "No runs match the current search or filter."
              : "No runs yet"}
          </div>
        ) : (
          filteredGroups.map((group) => (
            <section key={group.label} className="mb-5">
              <h3
                className="mb-2 text-[10px] font-semibold uppercase tracking-[0.08em]"
                style={{ color: theme.textSecondary }}
              >
                {group.label}
              </h3>
              <ul className="space-y-1.5">
                {group.runs.map((item: RunListItem) => {
                  const selected = currentSelectedRunId === item.id;

                  return (
                    <li key={item.id}>
                      <button
                        className="flex w-full items-start gap-2 rounded-[8px] border px-2 py-2 text-left"
                        aria-current={selected ? "true" : undefined}
                        onClick={() => selectRun(item.id)}
                        style={{
                          backgroundColor: selected
                            ? theme.activePanelBg
                            : "transparent",
                          borderColor: selected
                            ? theme.activePanelBorder
                            : "transparent",
                        }}
                        type="button"
                      >
                        <span
                          className="mt-[4px] h-[7px] w-[7px] shrink-0 rounded-full"
                          style={{
                            backgroundColor: statusColor(item.status, theme),
                          }}
                        />
                        <span className="min-w-0">
                          <span
                            className="block truncate text-[13px] font-semibold"
                            style={{ color: theme.textPrimary }}
                          >
                            {item.title}
                          </span>
                          <span
                            className="block truncate text-[11px]"
                            style={{ color: theme.textSecondary }}
                          >
                            {formatSessionMeta(item.agentName, item.timeLabel)}
                          </span>
                        </span>
                      </button>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))
        )}
      </div>
      <div
        className="flex h-[56px] items-center justify-start border-t px-4"
        style={{ borderColor: theme.panelBorder }}
      >
        <CustomAccountMenu menuPosition="left" showUsername />
      </div>
    </aside>
  );
}
