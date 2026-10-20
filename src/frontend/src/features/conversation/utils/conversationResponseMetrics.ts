import type { ConversationMessage } from "../contracts/conversationTypes";
import { summarizeConversationTokenUsage } from "./conversationTokenUsage";

export function formatResponseSeconds(seconds: number): string {
  if (seconds > 0 && seconds < 1) return "<1s";
  const total = Math.round(seconds);
  if (total < 60) return `${Math.round(seconds * 10) / 10}s`;
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const remaining = total % 60;
  return [
    hours ? `${hours}h` : "",
    minutes ? `${minutes}m` : "",
    remaining ? `${remaining}s` : "",
  ]
    .filter(Boolean)
    .join(" ");
}

export function getResponseMetrics(message: ConversationMessage) {
  const usage = summarizeConversationTokenUsage([message]);
  const rawUsage = message.properties?.usage as
    | Record<string, unknown>
    | undefined;
  const tokens = usage.hasUsage
    ? usage.totalTokens
    : rawUsage?.total_tokens === 0
      ? 0
      : undefined;
  const durationMs = message.properties?.build_duration;
  const rawSeconds =
    message.sessionMetadata?.response_elapsed_seconds ??
    (typeof durationMs === "number" ? durationMs / 1000 : undefined);
  let seconds =
    typeof rawSeconds === "number" &&
    Number.isFinite(rawSeconds) &&
    rawSeconds >= 0
      ? rawSeconds
      : undefined;
  let timeSource: "response" | "tool" | undefined =
    seconds === undefined ? undefined : "response";
  if (seconds === undefined) {
    const durations = new Map<string, number>();
    for (const [blockIndex, block] of message.contentBlocks.entries()) {
      if (!Array.isArray(block.contents)) continue;
      for (const [index, content] of block.contents.entries()) {
        if (
          content?.type === "tool_use" &&
          typeof content.duration === "number" &&
          Number.isFinite(content.duration) &&
          content.duration >= 0
        ) {
          const key = String(content.id ?? `${blockIndex}:${index}`);
          durations.set(key, content.duration);
        }
      }
    }
    if (durations.size) {
      seconds = [...durations.values()].reduce((sum, ms) => sum + ms, 0) / 1000;
      timeSource = "tool";
    }
  }
  const level =
    tokens === undefined
      ? undefined
      : tokens >= 20_000
        ? "High"
        : tokens >= 5_000
          ? "Elevated"
          : "Normal";
  return { tokens, seconds, level, timeSource };
}
