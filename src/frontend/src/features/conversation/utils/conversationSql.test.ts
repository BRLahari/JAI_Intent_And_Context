import type { ConversationMessage } from "../contracts/conversationTypes";
import {
  formatChatReply,
  getRecordedResultPreview,
  requestsSql,
  splitSqlReply,
} from "./conversationSql";

it.each([
  ["Show the SQL query", true],
  ["SQL please", true],
  ["send me sql query for searching sales in last 1 month", true],
  ["Give me a PostgreSQL query for sales", true],
  ["Show me the query for sales", true],
  ["What were sales yesterday?", false],
  ["Explain SQL database performance issues", false],
  ["Show totals without SQL", false],
  ["Don't show SQL", false],
])("detects explicit SQL request %s", (text, expected) => {
  expect(
    requestsSql({
      role: "user",
      text,
      contentBlocks: [],
    } as unknown as ConversationMessage),
  ).toBe(expected);
});
it("separates SQL from the normal reply", () => {
  expect(splitSqlReply("Total: 42\n```sql\nSELECT 42;\n```")).toEqual({
    prose: "Total: 42",
    sql: ["SELECT 42;"],
  });
});

it("renders greeting results as plain chat text", () => {
  expect(formatChatReply("| greeting |\n| --- |\n| hello |")).toBe("hello");
});

it("restores recorded dataframe preview without inventing omitted columns", () => {
  const message = {
    contentBlocks: [
      {
        contents: [
          {
            type: "tool_use",
            name: "run_sql_query",
            output: {
              content:
                "  order_id  ...  amount\n0  22  ...  1159.70\n99  2709  ...  655.00\n\n[100 rows x 15 columns]",
            },
          },
        ],
      },
    ],
  } as unknown as ConversationMessage;
  expect(getRecordedResultPreview(message)).toEqual({
    columns: ["order_id", "...", "amount"],
    rows: [
      ["22", "...", "1159.70"],
      ["2709", "...", "655.00"],
    ],
    truncated: true,
  });
});

it("removes redundant SQL headings while preserving results", () => {
  expect(
    formatChatReply(
      "### SQL (read-only) — sales in the last 1 month\n\n### Actual query results (evidence)\nReturned 100 rows.",
    ),
  ).toBe("### Actual query results (evidence)\nReturned 100 rows.");
});
