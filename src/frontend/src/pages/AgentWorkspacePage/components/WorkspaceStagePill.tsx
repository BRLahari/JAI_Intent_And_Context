import { useEffect, useState } from "react";
import type { WorkspaceTheme } from "../theme";
import type { AgentWorkspaceRun, RunStage, StepStatus } from "../types";
import "./workspace-stage-pill.css";

export function WorkspaceStagePill({
  label,
  stages,
  runStatus,
  theme,
}: {
  label: string;
  stages: RunStage[];
  runStatus: AgentWorkspaceRun["status"];
  theme: WorkspaceTheme;
}) {
  const completed = stages.filter((stage) => stage.status === "DONE").length;
  const status: StepStatus = stages.some((stage) => stage.status === "BLOCKED")
    ? "BLOCKED"
    : stages.some((stage) => stage.status === "ACTIVE")
      ? "ACTIVE"
      : stages.length > 0 && completed === stages.length
        ? "DONE"
        : "PENDING";
  const progress = stages.length ? completed / stages.length : 0;
  const moving = status === "ACTIVE" && runStatus === "RUNNING";
  const interrupted = status === "ACTIVE" && !moving;
  const activeTaskKey = stages.map((stage) => stage.id).join(":");
  const activeCount = stages.filter(
    (stage) => stage.status === "ACTIVE",
  ).length;
  const [visualProgress, setVisualProgress] = useState(progress);

  useEffect(() => {
    setVisualProgress(0);
  }, [activeTaskKey]);

  useEffect(() => {
    setVisualProgress((current) =>
      status === "PENDING" && progress === 0 ? 0 : Math.max(current, progress),
    );
  }, [status, progress]);

  useEffect(() => {
    if (!moving) return;
    const target = Math.min(
      0.95,
      progress + (activeCount * 0.9) / stages.length,
    );
    // Visual activity only: ease towards 90%, reserving a full tube and tick
    // for the real DONE event. Stop the timer when the run pauses or fails.
    const timer = window.setInterval(() => {
      setVisualProgress((current) =>
        Math.max(current, current + (target - current) * 0.06),
      );
    }, 500);
    return () => window.clearInterval(timer);
  }, [moving, activeTaskKey, progress, activeCount, stages.length]);

  const fillProgress =
    status === "DONE" ? 1 : Math.max(progress, Math.min(0.95, visualProgress));
  const color =
    status === "BLOCKED" || interrupted
      ? "#dc2626"
      : fillProgress >= 0.75 || status === "DONE"
        ? "#15803d"
        : fillProgress >= 0.35
          ? "#c2410c"
          : "#dc2626";
  const description =
    status === "DONE"
      ? "Complete"
      : status === "BLOCKED"
        ? "Blocked"
        : interrupted
          ? `Run ${runStatus.toLowerCase()}`
          : status === "ACTIVE"
            ? "Running; tube fill is estimated, completion follows task status"
            : "Waiting";

  return (
    <span
      className="workspace-stage-pill relative isolate inline-flex h-5 shrink-0 items-center gap-1 overflow-hidden whitespace-nowrap rounded border px-1.5 text-[10px]"
      aria-label={`${label} stage, ${status.toLowerCase()}`}
      aria-current={status === "ACTIVE" ? "step" : undefined}
      title={`${label}: ${description}${stages.length ? ` · ${completed}/${stages.length} tasks completed` : ""}`}
      style={{
        backgroundColor: theme.pillBg,
        borderColor: status === "PENDING" ? theme.pillBorder : color,
        color: status === "DONE" ? "#ffffff" : theme.textPrimary,
      }}
    >
      <span
        aria-hidden="true"
        className={`workspace-stage-fill absolute inset-y-0 left-0 -z-10${moving ? " workspace-stage-liquid" : ""}`}
        style={{
          width: `${fillProgress * 100}%`,
          backgroundColor: color,
          opacity: status === "DONE" ? 1 : 0.55,
        }}
      />
      <span>{label}</span>
      {status === "DONE" && <span aria-hidden="true">✓</span>}
      {(status === "BLOCKED" || interrupted) && (
        <span aria-hidden="true">!</span>
      )}
    </span>
  );
}
