import { render, screen } from "@testing-library/react";

import { workspaceDarkTheme } from "../theme";
import type { NormalizedMemoryLedgerRow } from "../types";
import { MemorySection } from "./MemorySection";

const createMemoryRow = (
  overrides: Partial<NormalizedMemoryLedgerRow> = {},
): NormalizedMemoryLedgerRow => ({
  id: "memory-row-1",
  scope: "session",
  key: "api_token",
  operation: "write",
  createdAt: "2026-06-08T00:00:00Z",
  displayValue: "[REDACTED]",
  redactedValue: "[REDACTED]",
  reason: "Created during workspace run",
  expiry: "—",
  rollbackAllowed: false,
  canRollback: false,
  ...overrides,
});

describe("MemorySection", () => {
  it("renders normalized display values without rendering raw values", () => {
    const unsafeRow = {
      ...createMemoryRow(),
      value: "raw-secret-token",
    } as NormalizedMemoryLedgerRow;

    render(
      <MemorySection
        section={{
          data: {
            items: [unsafeRow],
            safetySummary: [],
          },
          isLoading: false,
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByText("[REDACTED]")).toBeInTheDocument();
    expect(screen.queryByText("raw-secret-token")).not.toBeInTheDocument();
  });
});
