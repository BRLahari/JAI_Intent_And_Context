import { render, screen } from "@testing-library/react";
import { RbacGroupPageGuard } from "../../../../../../../rbac/frontend/guards/RbacGroupPageGuard";

const mockRbacState = {
  canAccessGroupPage: undefined as boolean | undefined,
  isLoading: false,
  isPending: false,
  isFetching: false,
};

jest.mock("@/controllers/API/queries/rbac", () => ({
  useCanAccessGroupPage: () => ({
    data: mockRbacState.canAccessGroupPage,
    isLoading: mockRbacState.isLoading,
    isPending: mockRbacState.isPending,
    isFetching: mockRbacState.isFetching,
  }),
}));

jest.mock("@/customization/components/custom-navigate", () => ({
  CustomNavigate: ({ to }: { to: string }) => (
    <div data-testid="custom-navigate">{to}</div>
  ),
}));

describe("RbacGroupPageGuard", () => {
  beforeEach(() => {
    mockRbacState.canAccessGroupPage = undefined;
    mockRbacState.isLoading = false;
    mockRbacState.isPending = false;
    mockRbacState.isFetching = false;
  });

  it("shows loading state instead of children or redirect while capability is loading", () => {
    mockRbacState.isLoading = true;

    render(
      <RbacGroupPageGuard>
        <div>Group Page</div>
      </RbacGroupPageGuard>,
    );

    expect(screen.getByText("Loading groups…")).toBeInTheDocument();
    expect(screen.queryByText("Group Page")).not.toBeInTheDocument();
    expect(screen.queryByTestId("custom-navigate")).not.toBeInTheDocument();
  });

  it("renders children after capability allows access", () => {
    mockRbacState.canAccessGroupPage = true;

    render(
      <RbacGroupPageGuard>
        <div>Group Page</div>
      </RbacGroupPageGuard>,
    );

    expect(screen.getByText("Group Page")).toBeInTheDocument();
  });

  it("redirects after capability denies access", () => {
    mockRbacState.canAccessGroupPage = false;

    render(
      <RbacGroupPageGuard>
        <div>Group Page</div>
      </RbacGroupPageGuard>,
    );

    expect(screen.getByTestId("custom-navigate")).toHaveTextContent("/");
    expect(screen.queryByText("Group Page")).not.toBeInTheDocument();
  });
});
