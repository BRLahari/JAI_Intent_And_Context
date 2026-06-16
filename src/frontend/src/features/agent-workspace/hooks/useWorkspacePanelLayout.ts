import {
  type PointerEvent as ReactPointerEvent,
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import {
  DEFAULT_INSPECTOR_WIDTH,
  DEFAULT_SIDEBAR_WIDTH,
  MAX_INSPECTOR_WIDTH,
  MAX_SIDEBAR_WIDTH,
  MIN_INSPECTOR_WIDTH,
  MIN_SIDEBAR_WIDTH,
  STORAGE_KEYS,
} from "@/features/agent-workspace/layout/constants";
import {
  clampResizableValue,
  useResizablePanel,
} from "@/features/agent-workspace/layout/hooks/useResizablePanel";

export type WorkspacePanelResizeSide = "left" | "right";

type CreatePanelResizeStartOptions = {
  side: WorkspacePanelResizeSide;
  width: number;
  min: number;
  max: number;
  setWidth: (width: number) => void;
  getActiveCleanup: () => (() => void) | null;
  setActiveCleanup: (cleanup: (() => void) | null) => void;
};

export const getWorkspaceDrawerPanelWidth = (width: number, max: number) =>
  Math.min(width, max);

export const getWorkspacePanelResizeWidth = ({
  side,
  startWidth,
  startX,
  currentX,
  min,
  max,
}: {
  side: WorkspacePanelResizeSide;
  startWidth: number;
  startX: number;
  currentX: number;
  min: number;
  max: number;
}) => {
  const delta = currentX - startX;
  const nextWidth = side === "left" ? startWidth + delta : startWidth - delta;

  return clampResizableValue(nextWidth, min, max);
};

export const createWorkspacePanelResizeStart = ({
  side,
  width,
  min,
  max,
  setWidth,
  getActiveCleanup,
  setActiveCleanup,
}: CreatePanelResizeStartOptions) => {
  return (event: ReactPointerEvent<HTMLDivElement>) => {
    getActiveCleanup()?.();
    event.preventDefault();

    const startX = event.clientX;
    const startWidth = width;
    const previousCursor = document.body.style.cursor;
    const previousUserSelect = document.body.style.userSelect;

    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";

    const handlePointerMove = (moveEvent: PointerEvent) => {
      setWidth(
        getWorkspacePanelResizeWidth({
          side,
          startWidth,
          startX,
          currentX: moveEvent.clientX,
          min,
          max,
        }),
      );
    };

    const stopResize = () => {
      document.removeEventListener("pointermove", handlePointerMove);
      document.removeEventListener("pointerup", stopResize);
      document.removeEventListener("pointercancel", stopResize);
      document.body.style.cursor = previousCursor;
      document.body.style.userSelect = previousUserSelect;
      setActiveCleanup(null);
    };

    document.addEventListener("pointermove", handlePointerMove);
    document.addEventListener("pointerup", stopResize);
    document.addEventListener("pointercancel", stopResize);
    setActiveCleanup(stopResize);
  };
};

export function useWorkspacePanelLayout() {
  const { value: sidebarWidth, setValue: setSidebarWidth } = useResizablePanel({
    defaultValue: DEFAULT_SIDEBAR_WIDTH,
    min: MIN_SIDEBAR_WIDTH,
    max: MAX_SIDEBAR_WIDTH,
    storageKey: STORAGE_KEYS.sidebarWidth,
  });
  const { value: inspectorWidth, setValue: setInspectorWidth } =
    useResizablePanel({
      defaultValue: DEFAULT_INSPECTOR_WIDTH,
      min: MIN_INSPECTOR_WIDTH,
      max: MAX_INSPECTOR_WIDTH,
      storageKey: STORAGE_KEYS.inspectorWidth,
    });
  const [isSidebarDrawerOpen, setIsSidebarDrawerOpen] = useState(false);
  const [isInspectorDrawerOpen, setIsInspectorDrawerOpen] = useState(false);
  const dragCleanupRef = useRef<(() => void) | null>(null);

  const setActiveCleanup = useCallback((cleanup: (() => void) | null) => {
    dragCleanupRef.current = cleanup;
  }, []);
  const getActiveCleanup = useCallback(() => dragCleanupRef.current, []);

  useEffect(
    () => () => {
      dragCleanupRef.current?.();
    },
    [],
  );

  const startSidebarResize = useMemo(
    () =>
      createWorkspacePanelResizeStart({
        side: "left",
        width: sidebarWidth,
        min: MIN_SIDEBAR_WIDTH,
        max: MAX_SIDEBAR_WIDTH,
        setWidth: setSidebarWidth,
        getActiveCleanup,
        setActiveCleanup,
      }),
    [getActiveCleanup, setActiveCleanup, setSidebarWidth, sidebarWidth],
  );

  const startInspectorResize = useMemo(
    () =>
      createWorkspacePanelResizeStart({
        side: "right",
        width: inspectorWidth,
        min: MIN_INSPECTOR_WIDTH,
        max: MAX_INSPECTOR_WIDTH,
        setWidth: setInspectorWidth,
        getActiveCleanup,
        setActiveCleanup,
      }),
    [getActiveCleanup, inspectorWidth, setActiveCleanup, setInspectorWidth],
  );

  const openSidebarDrawer = useCallback(() => setIsSidebarDrawerOpen(true), []);
  const closeSidebarDrawer = useCallback(
    () => setIsSidebarDrawerOpen(false),
    [],
  );
  const openInspectorDrawer = useCallback(
    () => setIsInspectorDrawerOpen(true),
    [],
  );
  const closeInspectorDrawer = useCallback(
    () => setIsInspectorDrawerOpen(false),
    [],
  );

  return {
    sidebarPanelProps: { width: sidebarWidth },
    sidebarDrawerPanelProps: {
      width: getWorkspaceDrawerPanelWidth(sidebarWidth, 360),
    },
    sidebarResizeHandleProps: { onResizeStart: startSidebarResize },
    inspectorPanelProps: { width: inspectorWidth },
    inspectorDrawerPanelProps: {
      width: getWorkspaceDrawerPanelWidth(inspectorWidth, 420),
    },
    inspectorResizeHandleProps: { onResizeStart: startInspectorResize },
    mainColumnProps: {
      className: "flex min-h-0 min-w-0 flex-1 flex-col",
      "data-testid": "agent-workspace-right-column",
    },
    isSidebarDrawerOpen,
    isInspectorDrawerOpen,
    openSidebarDrawer,
    closeSidebarDrawer,
    openInspectorDrawer,
    closeInspectorDrawer,
  };
}
