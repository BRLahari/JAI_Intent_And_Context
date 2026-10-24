import type { ReactNode } from "react";
import { ConversationVisualizations } from "./ConversationVisualizations";
import {
  extractDataPresentations,
  parseDataPresentation,
} from "./presentation";

/** Playground adapter; markdown editing, audio and copy retain the original text. */
export function AssistantVisualizedMessage({
  text,
  contentBlocks = [],
  streaming = false,
  children,
}: {
  text: string;
  contentBlocks?: unknown[];
  streaming?: boolean;
  children: (text: string) => ReactNode;
}) {
  const extracted = streaming
    ? { text, presentations: [] }
    : extractDataPresentations(text);
  const presentations = streaming
    ? []
    : [
        ...extracted.presentations,
        ...contentBlocks
          .map(parseDataPresentation)
          .filter((value): value is NonNullable<typeof value> => !!value),
      ]
        .filter(
          (value, index, values) =>
            values.findIndex(
              (other) => JSON.stringify(other) === JSON.stringify(value),
            ) === index,
        )
        .slice(0, 2);
  return (
    <>
      {children(extracted.text)}
      {presentations.map((presentation, index) => (
        <ConversationVisualizations key={index} presentation={presentation} />
      ))}
    </>
  );
}
