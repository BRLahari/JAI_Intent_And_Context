import type { WorkspaceRunStreamEvent } from "./workspaceRunEventsReducer";

const STATE_EVENTS = new Set([
  "run.status.updated",
  "run.stage.updated",
  "run.completed",
  "run.failed",
]);

/** One guard per subscribed run; reconnects retain the same replay watermark. */
export function createWorkspaceEventReplayGuard() {
  const seen = new Set<string>();
  let snapshotTime = 0;
  return (event: WorkspaceRunStreamEvent): boolean => {
    let envelope: Record<string, unknown>;
    try {
      envelope = JSON.parse(event.data || "{}");
      if (!envelope || typeof envelope !== "object") return true;
    } catch {
      return true; // Preserve the reducer's malformed-event handling.
    }
    const payload = (envelope.payload || envelope.data || {}) as Record<
      string,
      unknown
    >;
    const type =
      event.type === "message"
        ? String(envelope.event || envelope.type || "")
        : event.type;
    const snapshotUpdatedAt = payload.updated_at || payload.updatedAt;
    if (type === "run.created") {
      const updated =
        typeof snapshotUpdatedAt === "string"
          ? Date.parse(snapshotUpdatedAt)
          : 0;
      if (Number.isFinite(updated))
        snapshotTime = Math.max(snapshotTime, updated);
    }

    const timestamp =
      typeof envelope.timestamp === "string"
        ? Date.parse(envelope.timestamp)
        : 0;
    // The initial snapshot is current. Historical transitions must not replace
    // it with old RUNNING/DONE states or restart the completion timer.
    if (STATE_EVENTS.has(type) && timestamp > 0 && timestamp <= snapshotTime)
      return false;

    const id = payload.id || envelope.id || event.lastEventId;
    const key = id
      ? `${type}:${String(id)}${type === "run.created" ? `:${String(snapshotUpdatedAt || "")}` : ""}`
      : undefined;
    if (key && seen.has(key)) return false;
    if (key) seen.add(key);
    return true;
  };
}
