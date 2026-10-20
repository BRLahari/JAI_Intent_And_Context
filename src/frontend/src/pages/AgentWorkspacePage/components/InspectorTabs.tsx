import { useEffect, useRef, type ComponentType } from "react";
import { Activity, FileText, Info, Shield } from "lucide-react";

import { INSPECTOR_VISIBLE_TABS, WORKSPACE_TAB_LABELS } from "../constants";
import type { WorkspaceTheme } from "../theme";
import type { WorkspaceTab } from "../types";

const INSPECTOR_TAB_ICONS: Record<
  WorkspaceTab,
  ComponentType<{ className?: string }>
> = {
  overview: Info,
  guardrails: Shield,
  evidence: FileText,
  trace: Activity,
  memory: FileText,
  ops: Activity,
};

export const getInspectorTabId = (tab: WorkspaceTab) =>
  `run-inspector-tab-${tab}`;

export const getInspectorPanelId = (tab: WorkspaceTab) =>
  `run-inspector-panel-${tab}`;

export function InspectorTabs({
  activeTab,
  onTabChange,
  theme,
  tabDots,
}: {
  activeTab: WorkspaceTab;
  onTabChange: (tab: WorkspaceTab) => void;
  theme: WorkspaceTheme;
  tabDots?: Partial<Record<WorkspaceTab, boolean>>;
}) {
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const container = scrollRef.current;
    if (!container) return;

    const onWheel = (event: WheelEvent) => {
      // Preserve browser zoom and let the page scroll at either boundary.
      if (event.ctrlKey) return;
      const hasHorizontalIntent =
        Math.abs(event.deltaX) > Math.abs(event.deltaY);
      const delta = hasHorizontalIntent ? event.deltaX : event.deltaY;
      const pixels =
        delta *
        (event.deltaMode === 1
          ? 16
          : event.deltaMode === 2
            ? container.clientWidth
            : 1);
      const next = Math.max(
        0,
        Math.min(
          container.scrollWidth - container.clientWidth,
          container.scrollLeft + pixels,
        ),
      );
      if (next === container.scrollLeft || !event.cancelable) return;

      event.preventDefault();
      container.scrollLeft = next;
    };
    // React delegates wheel events using a passive listener, which cannot
    // cancel native scrolling. This listener explicitly opts out.
    container.addEventListener("wheel", onWheel, { passive: false });
    return () => container.removeEventListener("wheel", onWheel);
  }, []);

  return (
    <div
      className="relative flex h-[45px] min-w-0 items-center border-b"
      style={{ borderColor: theme.panelBorder, backgroundColor: theme.panelBg }}
    >
      <button
        type="button"
        aria-label="Scroll tabs left"
        title="Scroll tabs left"
        className="h-full w-6 shrink-0 text-lg"
        style={{ color: theme.textSecondary }}
        onClick={() =>
          scrollRef.current?.scrollBy({ left: -180, behavior: "smooth" })
        }
      >
        ‹
      </button>
      <div
        ref={scrollRef}
        className="h-full min-w-0 flex-1 overflow-x-auto overflow-y-hidden [scrollbar-width:thin]"
        tabIndex={0}
        aria-label="Scroll inspector tabs"
      >
        <div
          aria-label="Run inspector tabs"
          className="flex h-full min-w-max items-end gap-1"
          role="tablist"
        >
          {INSPECTOR_VISIBLE_TABS.map((tab) => {
            const isActive = tab === activeTab;
            const Icon = INSPECTOR_TAB_ICONS[tab];

            return (
              <button
                key={tab}
                aria-controls={getInspectorPanelId(tab)}
                aria-selected={isActive}
                id={getInspectorTabId(tab)}
                role="tab"
                type="button"
                className="h-full shrink-0 rounded-t-md px-3 text-sm font-medium"
                style={{
                  color: isActive ? theme.textPrimary : theme.textSecondary,
                  borderBottom: isActive
                    ? `2px solid ${theme.primaryStrong}`
                    : "2px solid transparent",
                  backgroundColor: isActive
                    ? theme.surfaceMuted
                    : "transparent",
                }}
                onClick={() => onTabChange(tab)}
              >
                <span className="inline-flex items-center gap-1.5 whitespace-nowrap">
                  <Icon className="h-3.5 w-3.5" />
                  {WORKSPACE_TAB_LABELS[tab]}
                  {tabDots?.[tab] ? (
                    <span
                      className="h-1.5 w-1.5 rounded-full"
                      data-testid={`inspector-tab-dot-${tab}`}
                      style={{
                        backgroundColor:
                          tab === "guardrails" ? "#f97316" : theme.error,
                      }}
                    />
                  ) : null}
                </span>
              </button>
            );
          })}
        </div>
      </div>
      <button
        type="button"
        aria-label="Scroll tabs right"
        title="Scroll tabs right"
        className="h-full w-6 shrink-0 text-lg"
        style={{ color: theme.textSecondary }}
        onClick={() =>
          scrollRef.current?.scrollBy({ left: 180, behavior: "smooth" })
        }
      >
        ›
      </button>
    </div>
  );
}
