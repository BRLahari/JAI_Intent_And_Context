import type { ConversationMessage } from "../contracts/conversationTypes";
import {
  formatResponseSeconds,
  getResponseMetrics,
} from "./conversationResponseMetrics";

it.each([
  [0.2, "<1s"],
  [2.5, "2.5s"],
  [60, "1m"],
  [68, "1m 8s"],
  [3661, "1h 1m 1s"],
] as const)(
  "formats %s seconds as %s without subsecond units",
  (seconds, expected) => {
    expect(formatResponseSeconds(seconds)).toBe(expected);
  },
);

it("uses each response's measured usage and converts legacy milliseconds", () => {
  const message = {
    role: "assistant",
    properties: {
      build_duration: 2500,
      usage: { input_tokens: 22000, output_tokens: 300, total_tokens: 22300 },
    },
    contentBlocks: [],
  } as unknown as ConversationMessage;
  expect(getResponseMetrics(message)).toEqual({
    tokens: 22300,
    seconds: 2.5,
    timeSource: "response",
    level: "High",
  });
  expect(
    getResponseMetrics({
      ...message,
      sessionMetadata: { response_elapsed_seconds: 12.4 },
    }).seconds,
  ).toBe(12.4);
});

it("does not fabricate missing usage or time", () => {
  expect(
    getResponseMetrics({
      role: "assistant",
      contentBlocks: [],
    } as unknown as ConversationMessage),
  ).toEqual({
    tokens: undefined,
    seconds: undefined,
    level: undefined,
    timeSource: undefined,
  });
});

it.each([
  [4999, "Normal"],
  [5000, "Elevated"],
  [19999, "Elevated"],
  [20000, "High"],
] as const)("classifies %s response tokens as %s", (tokens, level) => {
  const message = {
    role: "assistant",
    properties: { usage: { total_tokens: tokens } },
    contentBlocks: [],
  } as unknown as ConversationMessage;
  expect(getResponseMetrics(message).level).toBe(level);
});

it("uses recorded tool milliseconds when full response time is missing", () => {
  const message = {
    role: "assistant",
    contentBlocks: [
      { contents: [{ type: "tool_use", id: "sql", duration: 5335 }] },
    ],
  } as unknown as ConversationMessage;
  expect(getResponseMetrics(message)).toMatchObject({
    seconds: 5.335,
    timeSource: "tool",
  });
  expect(formatResponseSeconds(getResponseMetrics(message).seconds!)).toBe(
    "5.3s",
  );
  expect(
    getResponseMetrics({
      ...message,
      sessionMetadata: { response_elapsed_seconds: 8 },
    }),
  ).toMatchObject({ seconds: 8, timeSource: "response" });
});
