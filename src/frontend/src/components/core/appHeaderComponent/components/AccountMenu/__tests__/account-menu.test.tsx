import { act, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { useUtilityStore } from "@/stores/utilityStore";
import { AccountMenu } from "../index";

const mockAuthState = {
  isAdmin: false,
  autoLogin: false,
  userData: { username: "workspace-user" },
};

const mockDarkState = { version: "1.0.0", latestVersion: "1.0.0" };

jest.mock("react-icons/fa", () => ({
  FaDiscord: () => <span data-testid="discord-icon" />,
  FaGithub: () => <span data-testid="github-icon" />,
}));

jest.mock("@/components/common/genericIconComponent", () => ({
  __esModule: true,
  default: () => <span data-testid="icon-component" />,
  ForwardedIconComponent: () => <span data-testid="forwarded-icon-component" />,
}));

jest.mock("@/controllers/API/queries/auth", () => ({
  useLogout: () => ({ mutate: jest.fn() }),
}));

jest.mock("@/controllers/API/queries/rbac", () => ({
  useCanAccessGroupPage: () => ({ data: false }),
}));

jest.mock("@/customization/components/custom-profile-icon", () => ({
  CustomProfileIcon: () => <div data-testid="custom-profile-icon" />,
}));

jest.mock("@/customization/hooks/use-custom-navigate", () => ({
  useCustomNavigate: () => jest.fn(),
}));

jest.mock("@/customization/feature-flags", () => ({
  ENABLE_DATASTAX_LANGFLOW: false,
}));

jest.mock("@/stores/authStore", () => ({
  __esModule: true,
  default: (selector: (state: typeof mockAuthState) => unknown) =>
    selector(mockAuthState),
}));

jest.mock("@/stores/darkStore", () => ({
  useDarkStore: (selector: (state: typeof mockDarkState) => unknown) =>
    selector(mockDarkState),
}));

jest.mock("../../HeaderMenu/index", () => ({
  HeaderMenu: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  HeaderMenuToggle: ({
    children,
    fullWidth = true,
  }: {
    children: ReactNode;
    fullWidth?: boolean;
  }) => <div data-full-width={String(fullWidth)}>{children}</div>,
  HeaderMenuItems: ({ children }: { children: ReactNode }) => (
    <div>{children}</div>
  ),
  HeaderMenuItemButton: ({
    children,
    onClick,
  }: {
    children: ReactNode;
    onClick?: () => void;
  }) => <button onClick={onClick}>{children}</button>,
  HeaderMenuItemLink: ({ children }: { children: ReactNode }) => (
    <a>{children}</a>
  ),
}));

jest.mock("../../ThemeButtons/index", () => ({
  __esModule: true,
  default: () => <div data-testid="theme-buttons" />,
}));

describe("AccountMenu", () => {
  beforeEach(() => {
    mockAuthState.isAdmin = false;
    mockAuthState.autoLogin = false;
    mockAuthState.userData = { username: "workspace-user" };
    mockDarkState.version = "1.0.0";
    mockDarkState.latestVersion = "1.0.0";
    act(() => {
      useUtilityStore.setState({ hideLogoutButton: false });
    });
  });

  afterEach(() => {
    act(() => {
      useUtilityStore.setState({ hideLogoutButton: false });
    });
  });

  it("shows logout when hideLogoutButton is false", () => {
    render(<AccountMenu />);

    expect(screen.getByRole("button", { name: /logout/i })).toBeInTheDocument();
  });

  it("hides logout when hideLogoutButton is true", () => {
    act(() => {
      useUtilityStore.setState({ hideLogoutButton: true });
    });

    render(<AccountMenu />);

    expect(
      screen.queryByRole("button", { name: /logout/i }),
    ).not.toBeInTheDocument();
  });

  it("hides username in default AppHeader mode", () => {
    render(<AccountMenu />);

    expect(screen.queryByText("workspace-user")).not.toBeInTheDocument();
    expect(screen.getByTestId("custom-profile-icon")).toBeInTheDocument();
  });

  it("renders username and disables full-width trigger in showUsername mode", () => {
    render(<AccountMenu showUsername />);

    expect(screen.getByText("workspace-user")).toBeInTheDocument();
    expect(
      screen.getByText("workspace-user").closest("[data-full-width]"),
    ).toHaveAttribute("data-full-width", "false");
  });

  it("renders a dash without latest/update text when version is missing", () => {
    mockDarkState.version = "";
    mockDarkState.latestVersion = "1.0.0";

    render(<AccountMenu />);

    expect(screen.getByText("—")).toBeInTheDocument();
    expect(screen.queryByText(/update available/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/latest/i)).not.toBeInTheDocument();
  });
});
