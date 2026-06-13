import { render, screen } from "@testing-library/react";
import { AccountMenu } from "..";

const mockLogout = jest.fn();
const mockNavigate = jest.fn();
const mockAuthState = { isAdmin: false, autoLogin: false };
const mockDarkState = { version: "1.0.0", latestVersion: "1.0.0" };
const mockRbacState = { canAccessGroupPage: false, isLoading: false };

jest.mock("react-i18next", () => ({
  useTranslation: () => ({
    t: (key: string) =>
      ({
        "account.version": "Version",
        "account.latest": "Latest",
        "account.updateAvailable": "Update Available",
        "account.settings": "Settings",
        "account.adminPage": "Admin Page",
        "account.groupPage": "Group Page",
        "account.docs": "Docs",
        "account.logout": "Logout",
      })[key] ?? key,
  }),
}));

jest.mock("@/controllers/API/queries/auth", () => ({
  useLogout: () => ({ mutate: mockLogout }),
}));

jest.mock("@/controllers/API/queries/rbac", () => ({
  useCanAccessGroupPage: () => ({
    data: mockRbacState.canAccessGroupPage,
    isLoading: mockRbacState.isLoading,
  }),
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

jest.mock("@/customization/hooks/use-custom-navigate", () => ({
  useCustomNavigate: () => mockNavigate,
}));

jest.mock("@/customization/components/custom-profile-icon", () => ({
  CustomProfileIcon: () => <span data-testid="profile-icon" />,
}));

jest.mock("@/customization/feature-flags", () => ({
  ENABLE_DATASTAX_LANGFLOW: false,
}));

jest.mock("@/constants/constants", () => ({
  DATASTAX_DOCS_URL: "https://docs.datastax.com",
  DOCS_URL: "https://docs.langflow.org",
}));

jest.mock("@/utils/utils", () => ({
  cn: (...classes: string[]) => classes.filter(Boolean).join(" "),
  stripReleaseStageFromVersion: (version: string) => version,
}));

jest.mock("../../HeaderMenu", () => ({
  HeaderMenu: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  HeaderMenuToggle: ({ children }: { children: React.ReactNode }) => (
    <button type="button">{children}</button>
  ),
  HeaderMenuItems: ({ children }: { children: React.ReactNode }) => (
    <div>{children}</div>
  ),
  HeaderMenuItemButton: ({
    children,
    onClick,
  }: {
    children: React.ReactNode;
    onClick?: () => void;
  }) => (
    <button onClick={onClick} type="button">
      {children}
    </button>
  ),
  HeaderMenuItemLink: ({
    children,
    href,
  }: {
    children: React.ReactNode;
    href: string;
  }) => <a href={href}>{children}</a>,
}));

jest.mock("../../ThemeButtons", () => ({
  __esModule: true,
  default: () => <div data-testid="theme-buttons" />,
}));

beforeEach(() => {
  jest.clearAllMocks();
  mockAuthState.isAdmin = false;
  mockAuthState.autoLogin = false;
  mockRbacState.canAccessGroupPage = false;
  mockRbacState.isLoading = false;
});

describe("AccountMenu RBAC visibility", () => {
  it.each([
    ["superuser", true],
    ["OWNER", true],
    ["ADMIN", true],
  ])(
    "shows Group Page for %s when RBAC allows access",
    (_label, canAccessGroupPage) => {
      mockRbacState.canAccessGroupPage = canAccessGroupPage;

      render(<AccountMenu />);

      expect(screen.getByTestId("menu_group_page_button")).toHaveTextContent(
        "Group Page",
      );
    },
  );

  it("does not show Group Page for USER when RBAC denies access", () => {
    mockRbacState.canAccessGroupPage = false;

    render(<AccountMenu />);

    expect(
      screen.queryByTestId("menu_group_page_button"),
    ).not.toBeInTheDocument();
  });

  it("does not flash Group Page while RBAC capability is loading", () => {
    mockRbacState.canAccessGroupPage = undefined as unknown as boolean;
    mockRbacState.isLoading = true;

    render(<AccountMenu />);

    expect(
      screen.queryByTestId("menu_group_page_button"),
    ).not.toBeInTheDocument();
  });

  it("keeps Admin Page visible only for non-autologin admins", () => {
    mockAuthState.isAdmin = true;
    mockAuthState.autoLogin = false;
    const { rerender } = render(<AccountMenu />);
    expect(screen.getByTestId("menu_admin_page_button")).toHaveTextContent(
      "Admin Page",
    );

    mockAuthState.autoLogin = true;
    rerender(<AccountMenu />);
    expect(
      screen.queryByTestId("menu_admin_page_button"),
    ).not.toBeInTheDocument();

    mockAuthState.isAdmin = false;
    mockAuthState.autoLogin = false;
    rerender(<AccountMenu />);
    expect(
      screen.queryByTestId("menu_admin_page_button"),
    ).not.toBeInTheDocument();
  });
});
