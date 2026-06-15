import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { GroupDistributionsTab } from "../../../../rbac/frontend/pages/GroupPage/components/GroupDistributionsTab";

let mockUserData:
  | { id?: string; username?: string; is_superuser?: boolean }
  | undefined;
const mockUseGetRefreshFlowsQuery = jest.fn();

jest.mock(
  "@/controllers/API/queries/flows/use-get-refresh-flows-query",
  () => ({
    useGetRefreshFlowsQuery: (...args: unknown[]) =>
      mockUseGetRefreshFlowsQuery(...args),
  }),
);

jest.mock("@/controllers/API/queries/rbac", () => ({
  useDistributeGroupWorkflow: () => ({ mutate: jest.fn(), isPending: false }),
  useGetGroupDistributions: () => ({
    data: [],
    isLoading: false,
    isPending: false,
    isError: false,
  }),
  useGetGroupMembers: () => ({
    data: [
      { user_id: "target-user", username: "Target User", is_active: true },
    ],
  }),
}));

jest.mock("@/stores/authStore", () => ({
  __esModule: true,
  default: (selector: (state: unknown) => unknown) =>
    selector({ userData: mockUserData, isAdmin: false }),
}));

jest.mock("@/stores/alertStore", () => ({
  __esModule: true,
  default: (selector: (state: unknown) => unknown) =>
    selector({ setSuccessData: jest.fn(), setErrorData: jest.fn() }),
}));

jest.mock("@/components/ui/dialog", () => ({
  Dialog: ({ children, open }: { children: React.ReactNode; open: boolean }) =>
    open ? <div>{children}</div> : null,
  DialogContent: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  DialogDescription: ({ children }: { children: React.ReactNode }) => (
    <p>{children}</p>
  ),
  DialogFooter: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  DialogHeader: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  DialogTitle: ({ children }: { children: React.ReactNode }) => (
    <h2>{children}</h2>
  ),
}));

jest.mock("@/components/ui/select", () => ({
  Select: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  SelectContent: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  SelectItem: ({
    children,
    value,
  }: {
    children: React.ReactNode;
    value: string;
  }) => <div data-value={value}>{children}</div>,
  SelectTrigger: ({ children }: { children: React.ReactNode }) => (
    <button type="button">{children}</button>
  ),
  SelectValue: ({ placeholder }: { placeholder?: string }) => (
    <span>{placeholder}</span>
  ),
}));

const flows = [
  { id: "flow-without-owner", name: "Workflow Without Owner" },
  {
    id: "flow-owned-by-someone-else",
    name: "Workflow Owned By Someone Else",
    user_id: "other-user",
  },
];

const openDistributionModal = async () => {
  render(<GroupDistributionsTab groupId="group-id" />);
  await userEvent.click(
    screen.getByRole("button", { name: /new distribution/i }),
  );
};

describe("GroupDistributionsTab", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockUseGetRefreshFlowsQuery.mockReturnValue({ data: flows });
  });

  it("shows workflows returned by /flows when authStore.userData.id is missing", async () => {
    mockUserData = undefined;

    await openDistributionModal();

    expect(screen.getByText("Workflow Without Owner")).toBeInTheDocument();
    expect(
      screen.getByText("Workflow Owned By Someone Else"),
    ).toBeInTheDocument();
    expect(mockUseGetRefreshFlowsQuery).toHaveBeenCalledWith(
      { get_all: true },
      { enabled: true },
    );
  });

  it("shows workflows returned by /flows when authStore.userData.id does not match flow.user_id", async () => {
    mockUserData = { id: "current-user" };

    await openDistributionModal();

    expect(screen.getByText("Workflow Without Owner")).toBeInTheDocument();
    expect(
      screen.getByText("Workflow Owned By Someone Else"),
    ).toBeInTheDocument();
  });
});
