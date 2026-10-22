import { Clock3, Coins } from "lucide-react";
import type { ConversationMessage } from "../contracts/conversationTypes";
import {
  formatResponseSeconds,
  getResponseMetrics,
} from "../utils/conversationResponseMetrics";

export function ConversationResponseMetrics({
  message,
}: {
  message: ConversationMessage;
}) {
  if (message.role !== "assistant") return null;
  const { tokens, seconds, level, timeSource } = getResponseMetrics(message);
  const tone =
    level === "High"
      ? "text-red-700 border-red-500/20 bg-red-500/5 dark:text-red-300"
      : level === "Elevated"
        ? "text-amber-700 border-amber-500/20 bg-amber-500/5 dark:text-amber-300"
        : level === "Normal"
          ? "text-green-700 border-green-500/20 bg-green-500/5 dark:text-green-300"
          : "text-muted-foreground border-border";
  return (
    <div
      className="ml-auto flex flex-wrap items-center gap-1.5 text-[11px] font-medium tabular-nums"
      aria-label="Response usage"
    >
      <span
        className="inline-flex h-7 items-center gap-1.5 rounded-md border border-border/60 bg-muted/20 px-2 text-muted-foreground"
        title={
          timeSource === "tool"
            ? "Total recorded tool execution time for this message. Full response timing was not recorded."
            : "Elapsed time from submitting the question to this response. Measured in seconds or larger units."
        }
      >
        <Clock3 aria-hidden="true" className="h-3 w-3 opacity-70" />
        {seconds === undefined
          ? message.streaming
            ? "Time · generating…"
            : "Time unavailable"
          : `${timeSource === "tool" ? "Tool time" : "Time"} · ${formatResponseSeconds(seconds)}`}
      </span>
      <span
        className={`inline-flex h-7 items-center gap-1.5 rounded-md border px-2 ${tone}`}
        title="Tokens for this response, including input and output. Display thresholds: normal below 5,000; elevated 5,000–19,999; high 20,000 or more."
      >
        <Coins aria-hidden="true" className="h-3 w-3 opacity-70" />
        {tokens === undefined
          ? message.streaming
            ? "Tokens · generating…"
            : "Tokens unavailable"
          : `${tokens.toLocaleString("en-US")} tokens · ${level}`}
      </span>
    </div>
  );
}
