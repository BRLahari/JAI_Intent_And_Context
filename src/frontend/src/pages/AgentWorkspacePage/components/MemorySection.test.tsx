import { fireEvent, render, screen, within } from "@testing-library/react";
import type { ComponentProps } from "react";
import type { WorkspaceRunMemoryResponse } from "@/controllers/API/queries/workspace";
import { normalizeMemorySection } from "../normalizeMemorySection";
import { workspaceDarkTheme } from "../theme";
import type { InspectorSessionState } from "../types";
import { formatExpiry, MemorySection } from "./MemorySection";

const buildMemoryResponse = (
  overrides: Partial<WorkspaceRunMemoryResponse> = {},
): WorkspaceRunMemoryResponse => ({
  items: [
    {
      id: "memory-row-redacted",
      scope: "session",
      operation: "write",
      key: "api_token",
      value: "raw-secret-token",
      redactedValue: "[REDACTED TOKEN]",
      reason: "Created during workspace run",
      expiry: "2026-06-15",
      rollbackAllowed: true,
      createdAt: "2026-06-08T00:00:00Z",
      traceEventId: null,
      metadata: {},
    },
    {
      id: "memory-row-tenant",
      scope: "tenant",
      operation: "write",
      key: "tenant_preference",
      value: "tenant-visible-value",
      redactedValue: null,
      reason: "Tenant preference updated",
      expiresAt: "2026-06-16",
      rollbackAllowed: false,
      createdAt: "2026-06-08T00:01:00Z",
      traceEventId: null,
      metadata: {},
    },
    {
      id: "memory-row-user",
      scope: "user",
      operation: "read",
      key: "timezone",
      value: "UTC",
      redactedValue: null,
      reason: "Timezone read",
      expiry: null,
      rollbackAllowed: false,
      createdAt: "2026-06-08T00:02:00Z",
      traceEventId: null,
      metadata: {},
    },
  ],
  ...overrides,
});

const renderMemoryResponse = (
  response: WorkspaceRunMemoryResponse,
  props: Partial<ComponentProps<typeof MemorySection>> = {},
) => {
  const data = normalizeMemorySection(response);
  if (!data) {
    throw new Error("Memory response did not normalize");
  }

  return render(
    <MemorySection
      section={{ data, isLoading: false }}
      theme={workspaceDarkTheme}
      {...props}
    />,
  );
};

describe("MemorySection", () => {
  it("renders ledger rows from API-normalized section data and prefers redacted values", () => {
    renderMemoryResponse(buildMemoryResponse());

    expect(screen.getByText("Memory ledger")).toBeInTheDocument();
    // Key and value render as separate elements: what was remembered leads, and the
    // value is a clamped hint rather than a second copy of the answer.
    expect(screen.getByText("api_token")).toBeInTheDocument();
    expect(screen.getByText("[REDACTED TOKEN]")).toBeInTheDocument();
    expect(screen.getByText("tenant_preference")).toBeInTheDocument();
    expect(screen.getByText("tenant-visible-value")).toBeInTheDocument();
    expect(screen.getByText("timezone")).toBeInTheDocument();
    expect(screen.getByText("UTC")).toBeInTheDocument();
    expect(screen.getAllByText("write")).toHaveLength(2);
    expect(screen.getByText("read")).toBeInTheDocument();
    expect(screen.queryByText("raw-secret-token")).not.toBeInTheDocument();
  });

  it("renders an enabled rollback button for rollbackAllowed rows", () => {
    const onRollbackMemoryRow = jest.fn();
    renderMemoryResponse(buildMemoryResponse(), { onRollbackMemoryRow });

    const rollbackButton = screen.getByRole("button", { name: /rollback/i });

    expect(rollbackButton).toBeVisible();
    expect(rollbackButton).toBeEnabled();
  });

  it("hides rollback buttons for rows where rollbackAllowed is false", () => {
    const onRollbackMemoryRow = jest.fn();
    const response = buildMemoryResponse({
      items: buildMemoryResponse().items.map((item) => ({
        ...item,
        rollbackAllowed: false,
      })),
    });

    renderMemoryResponse(response, { onRollbackMemoryRow });

    expect(
      screen.queryByRole("button", { name: /rollback/i }),
    ).not.toBeInTheDocument();
    expect(screen.getByText("tenant_preference")).toBeInTheDocument();
    expect(screen.getByText("tenant-visible-value")).toBeInTheDocument();
  });

  it("calls rollback handler with the row id and a non-empty reason", () => {
    const onRollbackMemoryRow = jest.fn();
    renderMemoryResponse(buildMemoryResponse(), { onRollbackMemoryRow });

    fireEvent.click(screen.getByRole("button", { name: /rollback/i }));

    expect(onRollbackMemoryRow).toHaveBeenCalledTimes(1);
    expect(onRollbackMemoryRow).toHaveBeenCalledWith(
      "memory-row-redacted",
      expect.any(String),
    );
    expect(onRollbackMemoryRow.mock.calls[0][1]).toEqual(expect.any(String));
    expect(onRollbackMemoryRow.mock.calls[0][1].trim()).not.toHaveLength(0);
  });

  it("disables all rollback buttons while only the target row shows rollback progress", () => {
    const onRollbackMemoryRow = jest.fn();
    const response = buildMemoryResponse({
      items: buildMemoryResponse().items.map((item) => ({
        ...item,
        rollbackAllowed: true,
      })),
    });

    renderMemoryResponse(response, {
      actionState: {
        isRollingBack: true,
        rollingBackMemoryEntryId: "memory-row-redacted",
      },
      onRollbackMemoryRow,
    });

    const rollbackButtons = screen.getAllByRole("button", {
      name: /rollback memory row/i,
    });

    expect(rollbackButtons).toHaveLength(3);
    for (const button of rollbackButtons) {
      expect(button).toBeDisabled();
    }
    expect(screen.getByText("Rolling back…")).toBeInTheDocument();
    expect(screen.getAllByText("Rollback")).toHaveLength(2);
  });

  /* Commented out together with the export button in MemorySection. Uncomment both
     at once: these are the only coverage of that button's wiring.

  it("calls the export handler when the export button is clicked", () => {
    const onExportMemoryLedger = jest.fn();
    renderMemoryResponse(buildMemoryResponse(), { onExportMemoryLedger });

    const exportButton = screen.getByRole("button", {
      name: /export memory ledger/i,
    });
    expect(exportButton).toBeEnabled();

    fireEvent.click(exportButton);

    expect(onExportMemoryLedger).toHaveBeenCalledTimes(1);
  });

  it("disables the export button while export is in-flight", () => {
    const onExportMemoryLedger = jest.fn();
    renderMemoryResponse(buildMemoryResponse(), {
      actionState: { isExporting: true },
      onExportMemoryLedger,
    });

    expect(
      screen.getByRole("button", { name: /export memory ledger/i }),
    ).toBeDisabled();
  });
  */

  it("renders an action error while keeping the memory ledger visible", () => {
    renderMemoryResponse(buildMemoryResponse(), {
      actionState: { error: new Error("Unable to rollback memory row.") },
    });

    expect(
      screen.getByText("Unable to rollback memory row."),
    ).toBeInTheDocument();
    expect(screen.getByText("Memory ledger")).toBeInTheDocument();
    expect(screen.getByText("api_token")).toBeInTheDocument();
    expect(screen.getByText("[REDACTED TOKEN]")).toBeInTheDocument();
  });

  it("does not render the Safety summary panel", () => {
    renderMemoryResponse(buildMemoryResponse());

    // Removed as noise: four of its seven counts were structurally always zero
    // (scopes are user-only in v1) and "Rollbackable" only restated the buttons
    // already visible on each row. The counts are still computed and covered by
    // normalizeMemorySection's own tests, so restoring the panel is a render change.
    expect(screen.queryByText("Safety")).not.toBeInTheDocument();
    expect(screen.queryByText("Writes this run")).not.toBeInTheDocument();
    expect(screen.queryByText("Tenant scope")).not.toBeInTheDocument();
  });

  it("does not render the export action while it is commented out", () => {
    // Hidden rather than deleted: the handler, API hook and backend endpoint are all
    // still wired, so this flips back by uncommenting the button.
    renderMemoryResponse(buildMemoryResponse());

    expect(
      screen.queryByRole("button", { name: "Export memory ledger" }),
    ).not.toBeInTheDocument();
  });

  it("does not render static MEMORY_SAFETY_ITEMS labels", () => {
    renderMemoryResponse(buildMemoryResponse());

    expect(screen.queryByText("Sensitive PII")).not.toBeInTheDocument();
    expect(screen.queryByText("Rollback window")).not.toBeInTheDocument();
  });

  it("renders the loading state", () => {
    render(
      <MemorySection
        section={{ isLoading: true }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByTestId("inspector-section-loading")).toBeInTheDocument();
    expect(screen.getByText("Memory")).toBeInTheDocument();
  });

  it("renders the error retry state", () => {
    const onRetry = jest.fn();
    render(
      <MemorySection
        section={{
          isLoading: false,
          error: new Error("Memory failed"),
          onRetry,
        }}
        theme={workspaceDarkTheme}
      />,
    );

    expect(screen.getByTestId("inspector-section-error")).toBeInTheDocument();
    expect(screen.getByText("Memory failed")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it("renders the empty state", () => {
    renderMemoryResponse(buildMemoryResponse({ items: [] }));

    expect(screen.getByTestId("inspector-section-empty")).toBeInTheDocument();
    expect(
      screen.getByText("No data is available for this inspector section yet."),
    ).toBeInTheDocument();
  });

  it.each(["local-shell", "none"] as InspectorSessionState[])(
    "renders the no-run state for %s",
    (sessionState) => {
      renderMemoryResponse(buildMemoryResponse(), { sessionState });

      expect(screen.getByTestId("inspector-section-empty")).toBeInTheDocument();
      expect(
        screen.getByText("Run data will appear after first execution."),
      ).toBeInTheDocument();
      expect(screen.queryByText("[REDACTED TOKEN]")).not.toBeInTheDocument();
    },
  );
});

it("renders run-scoped memory entries", () => {
  renderMemoryResponse(
    buildMemoryResponse({
      items: [
        {
          id: "memory-row-run",
          scope: "run",
          operation: "write",
          key: "memory_smoke_code",
          value: "ORCHID-731",
          redactedValue: null,
          reason: "Stored during this run",
          expiry: null,
          rollbackAllowed: false,
          createdAt: "2026-06-08T00:00:00Z",
          traceEventId: null,
          source: "workspace_memory_probe",
          metadata: {},
        },
      ],
    }),
  );

  expect(screen.getByText("memory_smoke_code")).toBeInTheDocument();
  expect(screen.getByText("ORCHID-731")).toBeInTheDocument();
  expect(screen.getByText("write")).toBeInTheDocument();
  expect(
    screen.getByText("Source: workspace_memory_probe", { exact: false }),
  ).toBeInTheDocument();
  expect(screen.getByText("run")).toBeInTheDocument();
});

describe("formatExpiry", () => {
  const now = new Date("2026-08-08T21:00:00Z").getTime();

  it("reports time remaining rather than an ISO timestamp", () => {
    // The raw value the backend sends is unreadable at a glance, which is the whole
    // reason this exists: "2026-08-08T21:42:57.283329Z" does not tell a reader
    // whether the row is still live.
    expect(formatExpiry("2026-08-08T21:30:00Z", now).label).toBe(
      "Expires in 30m",
    );
    expect(formatExpiry("2026-08-09T01:00:00Z", now).label).toBe(
      "Expires in 4h",
    );
    expect(formatExpiry("2026-08-08T23:30:00Z", now).label).toBe(
      "Expires in 2h 30m",
    );
    expect(formatExpiry("2026-08-11T21:00:00Z", now).label).toBe(
      "Expires in 3 days",
    );
    expect(formatExpiry("2026-08-09T21:00:00Z", now).label).toBe(
      "Expires in 1 day",
    );
  });

  it("carries rounded-up minutes into the hour instead of showing 60m", () => {
    // The bug as seen in the UI: 3h 59m 40s rendered as "Expires in 3h 60m".
    expect(formatExpiry("2026-08-09T00:59:40Z", now).label).toBe(
      "Expires in 4h",
    );
    // One minute earlier it ticks down normally.
    expect(formatExpiry("2026-08-09T00:59:00Z", now).label).toBe(
      "Expires in 3h 59m",
    );
    // Same carry at the other boundaries: never "60m", never "23h 60m".
    expect(formatExpiry("2026-08-08T21:59:40Z", now).label).toBe(
      "Expires in 1h",
    );
    expect(formatExpiry("2026-08-09T20:59:40Z", now).label).toBe(
      "Expires in 1 day",
    );
  });

  it("marks past expiries as expired", () => {
    expect(formatExpiry("2026-08-08T20:00:00Z", now).label).toBe("Expired");
  });

  it("keeps the absolute time available as a tooltip", () => {
    expect(formatExpiry("2026-08-09T01:00:00Z", now).title).toBeTruthy();
  });

  it("handles missing and unparsable values without rendering a broken date", () => {
    for (const value of [null, undefined, "", "   ", "\u2014", "not-a-date"]) {
      expect(formatExpiry(value, now).label).toBe("No expiry");
    }
  });
});
