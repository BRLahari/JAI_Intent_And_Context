import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactNode } from "react";
import type { Group } from "../../../../../rbac/frontend/types";
import { RbacGroupPageGuard } from "../../../../../rbac/frontend/guards/RbacGroupPageGuard";
import GroupPage from "../../../../../rbac/frontend/pages/GroupPage";
import {
  GroupAuditTab,
  GroupDistributionsTab,
  GroupMembersTab,
  GroupPermissionsTab,
  GroupWorkflowsTab,
} from "../../../../../rbac/frontend/pages/GroupPage/components";

const mockNavigate = jest.fn();
const mockCustomNavigate = jest.fn();
const mockSetSuccessData = jest.fn();
const mockSetErrorData = jest.fn();
const mockCreateGroup = jest.fn();
const mockUpdatePermissions = jest.fn();
const mockAssignWorkflow = jest.fn();
const mockDistributeWorkflow = jest.fn();
const mockAddMember = jest.fn();
const mockUpdateMemberRole = jest.fn();
const mockDeleteMember = jest.fn();

const mockAuthState = {
  isAdmin: false,
  userData: {
    id: "current-user",
    username: "Current User",
    is_superuser: false,
  },
};

const mockRbacState = {
  canAccessGroupPage: true,
  groups: [] as Group[],
  groupDetail: undefined as Group | undefined,
  groupDetailCalls: [] as {
    params: { groupId: string };
    options?: Record<string, unknown>;
  }[],
  members: [] as Record<string, unknown>[],
  permissions: [] as Record<string, unknown>[],
  workflows: [] as Record<string, unknown>[],
  workflowsError: undefined as unknown,
  workflowsIsError: false,
  workflowsIsLoading: false,
  workflowsRequestCount: 0,
  workflowReadCalls: [] as {
    hook: string;
    params: Record<string, string>;
    options?: Record<string, unknown>;
  }[],
  workflowReadData: {} as Record<string, unknown>,
  workflowReadError: undefined as unknown,
  workflowReadIsError: false,
  distributions: [] as Record<string, unknown>[],
  audit: { items: [] as Record<string, unknown>[], total: 0 },
  receivedMarkers: {} as Record<string, unknown>,
  searchUsers: [] as Record<string, unknown>[],
};

const mockFlowsState = {
  flows: [] as Record<string, unknown>[],
};

jest.mock("react-i18next", () => ({
  useTranslation: () => ({ t: (key: string) => key }),
}));

jest.mock("@/customization/components/custom-navigate", () => ({
  CustomNavigate: (props: { to: string; replace?: boolean }) => {
    mockNavigate(props);
    return <div data-testid="custom-navigate">{props.to}</div>;
  },
}));

jest.mock("@/customization/hooks/use-custom-navigate", () => ({
  useCustomNavigate: () => mockCustomNavigate,
}));

jest.mock("@/stores/authStore", () => ({
  __esModule: true,
  default: (selector: (state: typeof mockAuthState) => unknown) =>
    selector(mockAuthState),
}));

jest.mock("@/stores/alertStore", () => ({
  __esModule: true,
  default: (
    selector: (state: {
      setSuccessData: typeof mockSetSuccessData;
      setErrorData: typeof mockSetErrorData;
    }) => unknown,
  ) =>
    selector({
      setSuccessData: mockSetSuccessData,
      setErrorData: mockSetErrorData,
    }),
}));

jest.mock("@/components/common/genericIconComponent", () => ({
  __esModule: true,
  default: ({ name }: { name: string }) => (
    <span data-testid={`icon-${name}`} />
  ),
}));

jest.mock("@/customization/components/custom-loader", () => ({
  __esModule: true,
  default: () => <div>Loading</div>,
}));

jest.mock("@/components/ui/button", () => ({
  Button: ({
    children,
    disabled,
    loading,
    onClick,
    ...props
  }: {
    children: ReactNode;
    disabled?: boolean;
    loading?: boolean;
    onClick?: () => void;
  } & Record<string, unknown>) => (
    <button
      disabled={disabled || loading}
      onClick={onClick}
      type="button"
      {...props}
    >
      {children}
    </button>
  ),
}));

jest.mock("@/components/ui/input", () => ({
  Input: (props: React.InputHTMLAttributes<HTMLInputElement>) => (
    <input {...props} />
  ),
}));

jest.mock("@/components/ui/checkbox", () => ({
  Checkbox: ({
    checked,
    disabled,
    onCheckedChange,
    ...props
  }: {
    checked?: boolean;
    disabled?: boolean;
    onCheckedChange?: (checked: boolean) => void;
  } & React.InputHTMLAttributes<HTMLInputElement>) => (
    <input
      aria-checked={checked}
      checked={checked}
      disabled={disabled}
      onChange={(event) => onCheckedChange?.(event.target.checked)}
      type="checkbox"
      {...props}
    />
  ),
}));

jest.mock("@/components/ui/select", () => ({
  Select: ({
    children,
    value,
    onValueChange,
  }: {
    children: ReactNode;
    value?: string;
    onValueChange?: (value: string) => void;
  }) => (
    <select
      value={value}
      onChange={(event) => onValueChange?.(event.target.value)}
    >
      {children}
    </select>
  ),
  SelectTrigger: ({ children }: { children?: ReactNode }) => <>{children}</>,
  SelectValue: ({ placeholder }: { placeholder?: string }) => (
    <option value="">{placeholder}</option>
  ),
  SelectContent: ({ children }: { children: ReactNode }) => <>{children}</>,
  SelectItem: ({ children, value }: { children: ReactNode; value: string }) => (
    <option value={value}>{children}</option>
  ),
}));

jest.mock("@/components/ui/dialog", () => ({
  Dialog: ({ children, open }: { children: ReactNode; open?: boolean }) =>
    open ? <div>{children}</div> : null,
  DialogContent: ({ children }: { children: ReactNode }) => (
    <div role="dialog">{children}</div>
  ),
  DialogDescription: ({ children }: { children: ReactNode }) => (
    <p>{children}</p>
  ),
  DialogFooter: ({ children }: { children: ReactNode }) => (
    <footer>{children}</footer>
  ),
  DialogHeader: ({ children }: { children: ReactNode }) => (
    <header>{children}</header>
  ),
  DialogTitle: ({ children }: { children: ReactNode }) => <h2>{children}</h2>,
}));

jest.mock("@/components/ui/tabs", () => ({
  Tabs: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  TabsContent: ({ children }: { children: ReactNode }) => (
    <section>{children}</section>
  ),
  TabsList: ({ children }: { children: ReactNode }) => <div>{children}</div>,
  TabsTrigger: ({ children }: { children: ReactNode }) => (
    <button type="button">{children}</button>
  ),
}));

jest.mock("@/components/ui/table", () => ({
  Table: ({ children }: { children: ReactNode }) => <table>{children}</table>,
  TableBody: ({ children }: { children: ReactNode }) => (
    <tbody>{children}</tbody>
  ),
  TableCell: ({
    children,
    ...props
  }: {
    children: ReactNode;
  } & React.TdHTMLAttributes<HTMLTableCellElement>) => (
    <td {...props}>{children}</td>
  ),
  TableHead: ({
    children,
    ...props
  }: {
    children: ReactNode;
  } & React.ThHTMLAttributes<HTMLTableCellElement>) => (
    <th {...props}>{children}</th>
  ),
  TableHeader: ({ children }: { children: ReactNode }) => (
    <thead>{children}</thead>
  ),
  TableRow: ({ children }: { children: ReactNode }) => <tr>{children}</tr>,
}));

jest.mock(
  "@/controllers/API/queries/flows/use-get-refresh-flows-query",
  () => ({
    useGetRefreshFlowsQuery: () => ({ data: mockFlowsState.flows }),
  }),
);

jest.mock("@/controllers/API/queries/rbac", () => ({
  useCanAccessGroupPage: () => ({ data: mockRbacState.canAccessGroupPage }),
  useGetGroups: () => ({ data: mockRbacState.groups }),
  useGetGroup: (
    params: { groupId: string },
    options?: Record<string, unknown>,
  ) => {
    mockRbacState.groupDetailCalls.push({ params, options });
    return { data: mockRbacState.groupDetail };
  },
  useCreateGroup: () => ({ mutate: mockCreateGroup, isPending: false }),
  useGetGroupMembers: () => ({ data: mockRbacState.members }),
  useSearchGroupUsers: () => ({ data: mockRbacState.searchUsers }),
  useAddGroupMember: () => ({ mutate: mockAddMember, isPending: false }),
  useUpdateGroupMemberRole: () => ({
    mutate: mockUpdateMemberRole,
    isPending: false,
  }),
  useDeleteGroupMember: () => ({ mutate: mockDeleteMember, isPending: false }),
  useGetGroupPermissions: () => ({ data: mockRbacState.permissions }),
  useUpdateGroupPermissions: () => ({
    mutate: mockUpdatePermissions,
    isPending: false,
  }),
  useGetGroupWorkflows: () => {
    mockRbacState.workflowsRequestCount += 1;
    return {
      data: mockRbacState.workflows,
      error: mockRbacState.workflowsError,
      isError: mockRbacState.workflowsIsError,
      isLoading: mockRbacState.workflowsIsLoading,
      isPending: mockRbacState.workflowsIsLoading,
    };
  },
  useAssignGroupWorkflow: () => ({
    mutate: mockAssignWorkflow,
    isPending: false,
  }),
  useGetGroupWorkflow: (
    params: Record<string, string>,
    options?: Record<string, unknown>,
  ) => {
    mockRbacState.workflowReadCalls.push({
      hook: "detail",
      params,
      options,
    });
    return {
      data: mockRbacState.workflowReadData.detail,
      error: mockRbacState.workflowReadError,
      isError: mockRbacState.workflowReadIsError,
    };
  },
  useGetGroupWorkflowMessages: (
    params: Record<string, string>,
    options?: Record<string, unknown>,
  ) => {
    mockRbacState.workflowReadCalls.push({
      hook: "messages",
      params,
      options,
    });
    return {
      data: mockRbacState.workflowReadData.messages,
      error: mockRbacState.workflowReadError,
      isError: mockRbacState.workflowReadIsError,
    };
  },
  useGetGroupWorkflowLogs: (
    params: Record<string, string>,
    options?: Record<string, unknown>,
  ) => {
    mockRbacState.workflowReadCalls.push({
      hook: "logs",
      params,
      options,
    });
    return {
      data: mockRbacState.workflowReadData.logs,
      error: mockRbacState.workflowReadError,
      isError: mockRbacState.workflowReadIsError,
    };
  },
  useGetGroupWorkflowHistory: (
    params: Record<string, string>,
    options?: Record<string, unknown>,
  ) => {
    mockRbacState.workflowReadCalls.push({
      hook: "history",
      params,
      options,
    });
    return {
      data: mockRbacState.workflowReadData.history,
      error: mockRbacState.workflowReadError,
      isError: mockRbacState.workflowReadIsError,
    };
  },
  useGetReceivedWorkflowMarkers: () => ({
    data: mockRbacState.receivedMarkers,
  }),
  useGetGroupDistributions: () => ({ data: mockRbacState.distributions }),
  useDistributeGroupWorkflow: () => ({
    mutate: mockDistributeWorkflow,
    isPending: false,
  }),
  useGetGroupAudit: ({
    pagination,
  }: {
    pagination?: { offset?: number; limit?: number };
  }) => {
    const offset = pagination?.offset ?? 0;
    const limit = pagination?.limit ?? mockRbacState.audit.items.length;
    return {
      data: {
        items: mockRbacState.audit.items.slice(offset, offset + limit),
        total: mockRbacState.audit.total,
      },
    };
  },
}));

const baseGroup = {
  id: "group-1",
  name: "Platform",
  description: "Platform team",
  current_user_role: "OWNER",
};

const member = (overrides: Record<string, unknown>) => ({
  id: `member-${overrides.user_id}`,
  user_id: "user-1",
  username: "Member One",
  email: "member@example.com",
  role: "USER",
  is_active: true,
  added_by: "admin",
  added_at: "2026-01-01T00:00:00Z",
  removed_by: null,
  removed_at: null,
  ...overrides,
});

beforeEach(() => {
  jest.clearAllMocks();
  mockAuthState.isAdmin = false;
  mockAuthState.userData = {
    id: "current-user",
    username: "Current User",
    is_superuser: false,
  };
  mockRbacState.canAccessGroupPage = true;
  mockRbacState.groups = [];
  mockRbacState.groupDetail = undefined;
  mockRbacState.groupDetailCalls = [];
  mockRbacState.members = [];
  mockRbacState.permissions = [];
  mockRbacState.workflows = [];
  mockRbacState.workflowsError = undefined;
  mockRbacState.workflowsIsError = false;
  mockRbacState.workflowsIsLoading = false;
  mockRbacState.workflowsRequestCount = 0;
  mockRbacState.workflowReadCalls = [];
  mockRbacState.workflowReadData = {};
  mockRbacState.workflowReadError = undefined;
  mockRbacState.workflowReadIsError = false;
  mockRbacState.distributions = [];
  mockRbacState.audit = { items: [], total: 0 };
  mockRbacState.receivedMarkers = {};
  mockRbacState.searchUsers = [];
  mockFlowsState.flows = [];
});

describe("RbacGroupPageGuard", () => {
  it.each([
    [
      "superuser",
      { isAdmin: true, userData: { id: "root", is_superuser: true } },
      true,
    ],
    [
      "OWNER",
      { isAdmin: false, userData: { id: "owner", is_superuser: false } },
      true,
    ],
    [
      "ADMIN",
      { isAdmin: false, userData: { id: "admin", is_superuser: false } },
      true,
    ],
  ])(
    "allows %s states when the access hook permits the page",
    (_label, authState, canAccess) => {
      Object.assign(mockAuthState, authState);
      mockRbacState.canAccessGroupPage = canAccess;

      render(
        <RbacGroupPageGuard>
          <div>Allowed group content</div>
        </RbacGroupPageGuard>,
      );

      expect(screen.getByText("Allowed group content")).toBeInTheDocument();
      expect(mockNavigate).not.toHaveBeenCalled();
    },
  );

  it("denies USER states when the access hook rejects the page", () => {
    mockRbacState.canAccessGroupPage = false;

    render(
      <RbacGroupPageGuard>
        <div>Allowed group content</div>
      </RbacGroupPageGuard>,
    );

    expect(screen.queryByText("Allowed group content")).not.toBeInTheDocument();
    expect(screen.getByTestId("custom-navigate")).toHaveTextContent("/");
    expect(mockNavigate).toHaveBeenCalledWith({ to: "/", replace: true });
  });
});

describe("GroupPage list", () => {
  beforeEach(() => {
    mockRbacState.groups = [
      {
        id: "group-1",
        name: "Platform",
        description: "Core platform",
        is_enabled: true,
        owner_count: 1,
        admin_count: 2,
        member_count: 3,
        workflow_count: 4,
        created_by: "root",
        created_at: "2026-01-01T00:00:00Z",
        updated_at: "2026-02-01T00:00:00Z",
      },
      {
        id: "group-2",
        name: "Data Science",
        description: "Models",
        is_enabled: false,
        owner_count: 1,
        admin_count: 1,
        member_count: 4,
        workflow_count: 5,
        created_by: "analyst",
        created_at: "2026-03-01T00:00:00Z",
        updated_at: "2026-04-01T00:00:00Z",
      },
    ];
  });

  it("renders search, expected table columns, and filters group rows", async () => {
    const user = userEvent.setup();
    render(<GroupPage />);

    [
      "Name",
      "Enabled",
      "Owner Count",
      "Admin Count",
      "Member Count",
      "Workflow Count",
      "Created By",
      "Created At",
      "Updated At",
      "Actions",
    ].forEach((column) =>
      expect(
        screen.getByRole("columnheader", { name: column }),
      ).toBeInTheDocument(),
    );

    await user.type(screen.getByPlaceholderText("Search groups"), "data");

    const dataScienceCells = within(
      screen.getByText("Data Science").closest("tr")!,
    ).getAllByRole("cell");
    expect(dataScienceCells[2]).toHaveTextContent("1");
    expect(dataScienceCells[3]).toHaveTextContent("1");
    expect(dataScienceCells[4]).toHaveTextContent("4");
    expect(dataScienceCells[5]).toHaveTextContent("5");
    expect(screen.queryByText("Platform")).not.toBeInTheDocument();
  });

  it("shows New Group only for superusers", () => {
    const { rerender } = render(<GroupPage />);
    expect(
      screen.queryByRole("button", { name: "New Group" }),
    ).not.toBeInTheDocument();

    mockAuthState.userData = { id: "root", is_superuser: true };
    rerender(<GroupPage />);
    expect(
      screen.getByRole("button", { name: "New Group" }),
    ).toBeInTheDocument();
  });

  it("preserves actor role from the detail response in the overview dialog", async () => {
    const user = userEvent.setup();
    mockRbacState.groups = [
      {
        id: "group-1",
        name: "Platform",
        description: "Platform list",
        is_enabled: true,
        current_user_role: "OWNER",
      },
    ];
    mockRbacState.groupDetail = {
      id: "group-1",
      name: "Platform",
      description: "Platform detail",
      is_enabled: true,
      current_user_role: "OWNER",
      membership_role: "OWNER",
    };

    render(<GroupPage />);

    await user.click(
      screen.getByRole("button", { name: "View Platform details" }),
    );

    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByText("Current user role")).toBeInTheDocument();
    expect(
      within(
        within(dialog).getByText("Current user role").closest("div")!,
      ).getByText("OWNER"),
    ).toBeInTheDocument();
  });

  it("uses refreshed group detail counts in the overview dialog", async () => {
    const user = userEvent.setup();
    mockRbacState.groups = [
      {
        id: "group-1",
        name: "Platform",
        description: "Stale list description",
        is_enabled: true,
        owner_count: 1,
        admin_count: 2,
        member_count: 3,
        workflow_count: 4,
        current_user_role: "OWNER",
      },
    ];
    mockRbacState.groupDetail = {
      id: "group-1",
      name: "Platform",
      description: "Refreshed detail description",
      is_enabled: true,
      owner_count: 7,
      admin_count: 8,
      member_count: 9,
      workflow_count: 10,
    };

    render(<GroupPage />);

    await user.click(
      screen.getByRole("button", { name: "View Platform details" }),
    );

    const dialog = screen.getByRole("dialog");

    expect(
      within(dialog).getAllByText("Refreshed detail description"),
    ).toHaveLength(2);
    expect(
      within(dialog).queryByText("Stale list description"),
    ).not.toBeInTheDocument();
    expect(
      within(within(dialog).getByText("Owners").closest("div")!).getByText("7"),
    ).toBeInTheDocument();
    expect(
      within(within(dialog).getByText("Admins").closest("div")!).getByText("8"),
    ).toBeInTheDocument();
    expect(
      within(
        within(dialog).getAllByText("Members")[1].closest("div")!,
      ).getByText("9"),
    ).toBeInTheDocument();
    expect(
      within(
        within(dialog).getAllByText("Workflows")[1].closest("div")!,
      ).getByText("10"),
    ).toBeInTheDocument();
    expect(
      within(
        within(dialog).getByText("Current user role").closest("div")!,
      ).getByText("OWNER"),
    ).toBeInTheDocument();
    expect(mockRbacState.groupDetailCalls).toContainEqual({
      params: { groupId: "group-1" },
      options: expect.objectContaining({
        enabled: true,
        retry: false,
        refetchOnWindowFocus: false,
        throwOnError: false,
      }),
    });
  });

  it("requires an owner and permission template when creating a group", async () => {
    const user = userEvent.setup();
    mockAuthState.userData = { id: "root", is_superuser: true };
    mockRbacState.searchUsers = [
      { id: "owner-1", username: "owner.one", email: "owner@example.com" },
    ];

    render(<GroupPage />);

    await user.click(screen.getByRole("button", { name: "New Group" }));

    const createButton = screen.getByRole("button", { name: "Create Group" });
    expect(createButton).toBeDisabled();

    await user.type(screen.getByLabelText("Name"), "Platform Owners");
    await user.type(screen.getByLabelText("Owner username search"), "owner");
    expect(createButton).toBeDisabled();

    const [ownerSelect, permissionTemplateSelect] =
      screen.getAllByRole("combobox");
    await user.selectOptions(ownerSelect, "owner-1");
    expect(createButton).toBeDisabled();

    await user.selectOptions(permissionTemplateSelect, "standard");
    expect(createButton).not.toBeDisabled();

    await user.click(createButton);

    expect(mockCreateGroup).toHaveBeenCalledWith(
      {
        name: "Platform Owners",
        description: null,
        owner_user_ids: ["owner-1"],
        permission_template: expect.arrayContaining([
          "Workflow:Read",
          "Group:ManageMembers",
        ]),
      },
      expect.any(Object),
    );
  });
});

describe("GroupWorkflowsTab", () => {
  it("renders backend workflow permission errors instead of lingering loading state", () => {
    mockRbacState.workflowsError = {
      response: {
        status: 403,
        data: { detail: "You do not have permission to read workflows." },
      },
    };
    mockRbacState.workflowsIsError = true;
    mockRbacState.workflowsIsLoading = true;

    render(<GroupWorkflowsTab groupId="group-1" />);

    expect(screen.getByText("Unable to load workflows")).toBeInTheDocument();
    expect(
      screen.getByText("You do not have permission to read workflows."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Loading workflows…")).not.toBeInTheDocument();
    expect(mockRbacState.workflowsRequestCount).toBe(1);
  });
});

describe("GroupPage members integration", () => {
  it("hides OWNER and ADMIN row actions for ADMIN actors after detail opens without role metadata", async () => {
    const user = userEvent.setup();
    mockRbacState.groups = [
      {
        id: "group-1",
        name: "Platform",
        description: "Admin list role",
        is_enabled: true,
        current_user_role: "ADMIN",
      },
    ];
    mockRbacState.groupDetail = {
      id: "group-1",
      name: "Platform",
      description: "Detail missing role",
      is_enabled: true,
    };
    mockRbacState.members = [
      member({ user_id: "owner-1", username: "Owner One", role: "OWNER" }),
      member({ user_id: "admin-1", username: "Admin One", role: "ADMIN" }),
      member({ user_id: "user-1", username: "User One", role: "USER" }),
    ];

    render(<GroupPage />);

    await user.click(
      screen.getByRole("button", { name: "View Platform details" }),
    );
    const dialog = screen.getByRole("dialog");
    expect(
      within(dialog).getAllByText(
        "ADMIN users cannot manage OWNER or ADMIN members.",
      ),
    ).toHaveLength(2);

    for (const memberName of ["Owner One", "Admin One"]) {
      const row = within(dialog).getByText(memberName).closest("tr")!;
      expect(
        within(row).queryByRole("button", { name: "Remove" }),
      ).not.toBeInTheDocument();
      expect(
        within(row).queryByRole("button", { name: "Change Role" }),
      ).not.toBeInTheDocument();
      expect(within(row).queryByRole("combobox")).not.toBeInTheDocument();
    }

    const userRow = within(dialog).getByText("User One").closest("tr")!;
    expect(
      within(userRow).getByRole("button", { name: "Remove" }),
    ).toBeInTheDocument();
  });
});

describe("GroupMembersTab", () => {
  it("limits OWNER role actions while still allowing USER member actions", () => {
    mockRbacState.members = [
      member({ user_id: "owner-1", username: "Owner One", role: "OWNER" }),
      member({ user_id: "user-1", username: "User One", role: "USER" }),
    ];

    render(
      <GroupMembersTab
        group={{ ...baseGroup, current_user_role: "OWNER" } as never}
      />,
    );

    expect(
      screen.getByText(/OWNER members cannot be removed or downgraded/),
    ).toBeInTheDocument();
    expect(screen.getByText("User One")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Remove" })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: "Change Role" })).toHaveLength(
      1,
    );
  });

  it("hides ADMIN actor actions for OWNER and ADMIN targets", () => {
    mockRbacState.members = [
      member({ user_id: "owner-1", username: "Owner One", role: "OWNER" }),
      member({ user_id: "admin-1", username: "Admin One", role: "ADMIN" }),
      member({ user_id: "user-1", username: "User One", role: "USER" }),
    ];

    render(
      <GroupMembersTab
        group={{ ...baseGroup, current_user_role: "ADMIN" } as never}
      />,
    );

    expect(
      screen.getAllByText("ADMIN users cannot manage OWNER or ADMIN members."),
    ).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: "Remove" })).toHaveLength(1);
  });

  it("fails closed when the current user role is unknown", () => {
    mockRbacState.members = [
      member({ user_id: "user-1", username: "User One", role: "USER" }),
    ];

    render(
      <GroupMembersTab
        group={
          {
            ...baseGroup,
            current_user_role: undefined,
            membership_role: undefined,
          } as never
        }
      />,
    );

    expect(
      screen.getByText(
        "Your group role could not be determined. Member actions are disabled.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Remove" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Change Role" }),
    ).not.toBeInTheDocument();
  });
});

describe("GroupPermissionsTab", () => {
  it("lets superusers edit and save permissions", async () => {
    const user = userEvent.setup();
    mockAuthState.userData = { id: "root", is_superuser: true };
    mockRbacState.permissions = [
      { object_type: "Workflow", action: "Read", is_enabled: true },
    ];

    render(<GroupPermissionsTab group={baseGroup as never} />);

    const readCheckbox = screen.getByLabelText("Workflow Read");
    expect(readCheckbox).not.toBeDisabled();
    expect(
      screen.getByRole("button", { name: "Save Permissions" }),
    ).toBeDisabled();

    await user.click(screen.getByLabelText("Workflow Create"));

    expect(
      screen.getByRole("button", { name: "Save Permissions" }),
    ).not.toBeDisabled();
  });

  it.each(["OWNER", "ADMIN"])("renders %s permissions as read-only", (role) => {
    render(
      <GroupPermissionsTab
        group={{ ...baseGroup, current_user_role: role } as never}
      />,
    );

    expect(
      screen.getByText(
        "Your group role can review permissions, but controls are disabled.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Save Permissions" }),
    ).not.toBeInTheDocument();
    expect(screen.getByLabelText("Workflow Read")).toBeDisabled();
  });
});

describe("GroupWorkflowsTab", () => {
  it("does not show edit, run, or delete actions for cross-user workflows", () => {
    mockAuthState.userData = {
      id: "current-user",
      username: "Current User",
      is_superuser: false,
    };
    mockRbacState.workflows = [
      {
        workflow: {
          id: "flow-1",
          name: "Other User Workflow",
          project_id: "project-1",
          updated_at: "2026-02-01T00:00:00Z",
        },
        owner: { owner_id: "other-user", owner_username: "other" },
        can_distribute: true,
        assignment: {
          id: "assignment-1",
          assigned_by: "root",
          assigned_at: "2026-01-01T00:00:00Z",
          is_active: true,
        },
      },
    ];

    render(<GroupWorkflowsTab groupId="group-1" />);

    const row = screen.getByText("Other User Workflow").closest("tr")!;
    expect(
      within(row).getByRole("button", {
        name: "View Other User Workflow detail",
      }),
    ).toBeInTheDocument();
    expect(
      within(row).queryByRole("button", { name: /edit/i }),
    ).not.toBeInTheDocument();
    expect(
      within(row).queryByRole("button", { name: /run/i }),
    ).not.toBeInTheDocument();
    expect(
      within(row).queryByRole("button", { name: /delete/i }),
    ).not.toBeInTheDocument();
    expect(
      within(row).queryByRole("button", { name: "Distribute" }),
    ).not.toBeInTheDocument();
  });
  it("does not render row-level distribution actions for own distributable workflows", () => {
    mockAuthState.userData = {
      id: "current-user",
      username: "Current User",
      is_superuser: false,
    };
    mockRbacState.workflows = [
      {
        workflow: {
          id: "flow-own",
          name: "Own Distributable Workflow",
          project_id: "project-1",
          updated_at: "2026-02-01T00:00:00Z",
        },
        owner: { owner_id: "current-user", owner_username: "me" },
        can_distribute: true,
        assignment: {
          id: "assignment-1",
          assigned_by: "root",
          assigned_at: "2026-01-01T00:00:00Z",
          is_active: true,
        },
      },
    ];

    render(<GroupWorkflowsTab groupId="group-1" />);

    const row = screen.getByText("Own Distributable Workflow").closest("tr")!;
    expect(
      within(row).getByRole("button", {
        name: "View Own Distributable Workflow detail",
      }),
    ).toBeInTheDocument();
    expect(
      within(row).getByRole("button", {
        name: "View Own Distributable Workflow messages",
      }),
    ).toBeInTheDocument();
    expect(
      within(row).getByRole("button", {
        name: "View Own Distributable Workflow logs",
      }),
    ).toBeInTheDocument();
    expect(
      within(row).getByRole("button", {
        name: "View Own Distributable Workflow history",
      }),
    ).toBeInTheDocument();
    expect(
      within(row).queryByRole("button", { name: "Distribute" }),
    ).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Distribute" }),
    ).not.toBeInTheDocument();
    expect(mockDistributeWorkflow).not.toHaveBeenCalled();
  });

  it.each([
    [
      "detail",
      "Detail",
      "useGetGroupWorkflow",
      "View Other User Workflow detail",
    ],
    [
      "messages",
      "Messages",
      "useGetGroupWorkflowMessages",
      "View Other User Workflow messages",
    ],
    [
      "logs",
      "Logs",
      "useGetGroupWorkflowLogs",
      "View Other User Workflow logs",
    ],
    [
      "history",
      "History",
      "useGetGroupWorkflowHistory",
      "View Other User Workflow history",
    ],
  ])(
    "opens the %s read-only dialog and enables the matching API call",
    async (hookKey, label, _hookName, buttonName) => {
      const user = userEvent.setup();
      mockRbacState.workflows = [
        {
          workflow: {
            id: "flow-1",
            name: "Other User Workflow",
            project_id: "project-1",
            updated_at: "2026-02-01T00:00:00Z",
          },
          owner: { owner_id: "other-user", owner_username: "other" },
          can_distribute: false,
          assignment: {
            id: "assignment-1",
            assigned_by: "root",
            assigned_at: "2026-01-01T00:00:00Z",
            is_active: true,
          },
        },
      ];
      mockRbacState.workflowReadData = {
        [hookKey]: { secret: "******", status: "ok" },
      };

      render(<GroupWorkflowsTab groupId="group-1" />);
      await user.click(screen.getByRole("button", { name: buttonName }));

      const dialog = screen.getByRole("dialog");
      expect(
        within(dialog).getByText("Other User Workflow"),
      ).toBeInTheDocument();
      expect(within(dialog).getByText("other")).toBeInTheDocument();
      expect(within(dialog).getByText(label)).toBeInTheDocument();
      expect(
        within(dialog).getByText("Read-only administrative view"),
      ).toBeInTheDocument();
      expect(
        within(dialog).getByText(/"secret": "\*\*\*\*\*\*"/),
      ).toBeInTheDocument();
      expect(
        within(dialog).queryByRole("button", { name: /edit/i }),
      ).not.toBeInTheDocument();
      expect(
        within(dialog).queryByRole("button", { name: /run/i }),
      ).not.toBeInTheDocument();
      expect(
        within(dialog).queryByRole("button", { name: /delete/i }),
      ).not.toBeInTheDocument();
      expect(
        mockRbacState.workflowReadCalls.some(
          (call) =>
            call.hook === hookKey &&
            call.params.groupId === "group-1" &&
            call.params.flowId === "flow-1" &&
            call.options?.enabled === true &&
            call.options?.retry === false &&
            call.options?.refetchOnWindowFocus === false &&
            call.options?.throwOnError === false,
        ),
      ).toBe(true);
    },
  );

  it("shows 403 errors and clears selected read state on close", async () => {
    const user = userEvent.setup();
    mockRbacState.workflows = [
      {
        workflow: {
          id: "flow-1",
          name: "Other User Workflow",
          updated_at: "2026-02-01T00:00:00Z",
        },
        owner: { owner_id: "other-user" },
        assignment: {
          id: "assignment-1",
          assigned_by: "root",
          assigned_at: "2026-01-01T00:00:00Z",
          is_active: true,
        },
      },
    ];
    mockRbacState.workflowReadIsError = true;
    mockRbacState.workflowReadError = {
      response: { status: 403, data: { detail: "Forbidden workflow read" } },
    };

    render(<GroupWorkflowsTab groupId="group-1" />);
    await user.click(
      screen.getByRole("button", { name: "View Other User Workflow detail" }),
    );

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Forbidden workflow read",
    );
    await user.click(screen.getByRole("button", { name: "Close" }));

    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(
      screen.queryByText("Other User Workflow", { selector: "h2" }),
    ).not.toBeInTheDocument();
  });
});

describe("GroupDistributionsTab", () => {
  it("always excludes the current user and shows the self-exclusion helper text", async () => {
    const user = userEvent.setup();
    mockAuthState.userData = {
      id: "current-user",
      username: "Current User",
      is_superuser: false,
    };
    mockRbacState.members = [
      member({ user_id: "current-user", username: "Current User" }),
      member({ user_id: "teammate", username: "Team Mate" }),
    ];
    mockFlowsState.flows = [
      { id: "flow-1", name: "My Workflow", user_id: "current-user" },
    ];

    render(<GroupDistributionsTab groupId="group-1" />);
    await user.click(screen.getByRole("button", { name: "New Distribution" }));

    expect(screen.getByText("Sanitize notice")).toBeInTheDocument();
    expect(
      screen.getByText(/Secret values are always sanitized/),
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Your account is always excluded from distribution targets.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("checkbox", { name: "Exclude myself by default" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByText("1 active target member(s) will receive the workflow."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Current User")).not.toBeInTheDocument();
  });

  it("does not list the current user as a selectable target", async () => {
    const user = userEvent.setup();
    mockAuthState.userData = {
      id: "current-user",
      username: "Current User",
      is_superuser: false,
    };
    mockRbacState.members = [
      member({ user_id: "current-user", username: "Current User" }),
      member({ user_id: "teammate", username: "Team Mate" }),
    ];
    mockFlowsState.flows = [
      { id: "flow-1", name: "My Workflow", user_id: "current-user" },
    ];

    render(<GroupDistributionsTab groupId="group-1" />);

    await user.click(screen.getByRole("button", { name: "New Distribution" }));
    await user.selectOptions(screen.getAllByRole("combobox")[1], "selected");

    expect(
      screen.queryByRole("checkbox", { name: "Select Current User" }),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("checkbox", { name: "Select Team Mate" }),
    ).toBeInTheDocument();
    expect(screen.queryByText("Current User")).not.toBeInTheDocument();
  });

  it("falls back to username when excluding the current user from all-mode targets", async () => {
    const user = userEvent.setup();
    mockAuthState.userData = {
      username: "Current User",
      is_superuser: false,
    } as typeof mockAuthState.userData;
    mockRbacState.members = [
      member({ user_id: "renamed-current-id", username: "Current User" }),
      member({ user_id: "teammate", username: "Team Mate" }),
      member({ user_id: "inactive", username: "Inactive", is_active: false }),
    ];
    mockFlowsState.flows = [{ id: "flow-1", name: "My Workflow" }];

    render(<GroupDistributionsTab groupId="group-1" />);
    await user.click(screen.getByRole("button", { name: "New Distribution" }));

    expect(
      screen.getByText("1 active target member(s) will receive the workflow."),
    ).toBeInTheDocument();
    expect(screen.queryByText("Current User")).not.toBeInTheDocument();
    expect(screen.queryByText("Inactive")).not.toBeInTheDocument();
  });

  it("warns without disabling all-mode submit when local current user identity is missing", async () => {
    const user = userEvent.setup();
    mockAuthState.userData = {
      is_superuser: false,
    } as typeof mockAuthState.userData;
    mockRbacState.members = [
      member({ user_id: "teammate", username: "Team Mate" }),
    ];
    mockFlowsState.flows = [{ id: "flow-1", name: "My Workflow" }];

    render(<GroupDistributionsTab groupId="group-1" />);
    await user.click(screen.getByRole("button", { name: "New Distribution" }));
    await user.selectOptions(screen.getAllByRole("combobox")[0], "flow-1");

    expect(
      screen.getByText(
        /Current user could not be resolved locally; backend will still exclude your account\./,
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Submit Distribution" }),
    ).toBeEnabled();
  });

  it("submits selected-members distributions with active target_user_ids only", async () => {
    const user = userEvent.setup();
    mockAuthState.userData = {
      id: "current-user",
      username: "Current User",
      is_superuser: false,
    };
    mockRbacState.members = [
      member({ user_id: "current-user", username: "Current User" }),
      member({ user_id: "teammate", username: "Team Mate" }),
    ];
    mockFlowsState.flows = [
      { id: "flow-1", name: "My Workflow", user_id: "current-user" },
    ];

    render(<GroupDistributionsTab groupId="group-1" />);

    await user.click(screen.getByRole("button", { name: "New Distribution" }));
    await user.selectOptions(screen.getAllByRole("combobox")[0], "flow-1");
    await user.selectOptions(screen.getAllByRole("combobox")[1], "selected");
    await user.click(
      screen.getByRole("checkbox", { name: "Select Team Mate" }),
    );
    await user.click(
      screen.getByRole("button", { name: "Submit Distribution" }),
    );

    expect(mockDistributeWorkflow).toHaveBeenCalledWith(
      expect.objectContaining({
        all_active_members: false,
        target_user_ids: ["teammate"],
      }),
      expect.any(Object),
    );
  });

  it("submits all-members distributions with all_active_members and no target list", async () => {
    const user = userEvent.setup();
    mockAuthState.userData = {
      id: "current-user",
      username: "Current User",
      is_superuser: false,
    };
    mockRbacState.members = [
      member({ user_id: "current-user", username: "Current User" }),
      member({ user_id: "teammate", username: "Team Mate" }),
    ];
    mockFlowsState.flows = [
      { id: "flow-1", name: "My Workflow", user_id: "current-user" },
    ];

    render(<GroupDistributionsTab groupId="group-1" />);

    await user.click(screen.getByRole("button", { name: "New Distribution" }));
    await user.selectOptions(screen.getAllByRole("combobox")[0], "flow-1");
    await user.click(
      screen.getByRole("button", { name: "Submit Distribution" }),
    );

    expect(mockDistributeWorkflow).toHaveBeenCalledWith(
      expect.objectContaining({
        all_active_members: true,
        auto_assign_source_to_group: true,
        mode: "COPY",
        sanitize_secrets: true,
      }),
      expect.any(Object),
    );
    const [payload] = mockDistributeWorkflow.mock.calls[0];
    expect(payload.target_user_ids).not.toEqual(
      expect.arrayContaining([expect.any(String)]),
    );
  });
});

describe("GroupAuditTab", () => {
  it("renders audit pagination controls and page counts", async () => {
    const user = userEvent.setup();
    mockRbacState.audit = {
      total: 26,
      items: Array.from({ length: 26 }, (_, index) => ({
        id: `audit-${index}`,
        actor_username: "root",
        action: `group.action.${index}`,
        object_type: "group",
        object_id: "group-1",
        target_username: "target",
        group_id: "group-1",
        metadata: { index },
        created_at: "2026-01-01T00:00:00Z",
      })),
    };

    render(<GroupAuditTab groupId="group-1" />);

    expect(screen.getByText("Page 1 · 26 total")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Next" })).not.toBeDisabled();

    await user.click(screen.getByRole("button", { name: "Next" }));

    expect(screen.getByText("Page 2 · 26 total")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Previous" })).not.toBeDisabled();
    expect(screen.getByRole("button", { name: "Next" })).toBeDisabled();
    expect(screen.getByText("group.action.25")).toBeInTheDocument();
  });
});
