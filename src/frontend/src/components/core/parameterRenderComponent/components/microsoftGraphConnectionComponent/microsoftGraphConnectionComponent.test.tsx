import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import MicrosoftGraphConnectionComponent from ".";

const mutateAuthorize = jest.fn();
const mutateReconsent = jest.fn();
const mutateDelete = jest.fn();
const refetchSlot = jest.fn();
let slotData: Record<string, unknown> | undefined = {
  ok: true,
  data: { connected: false },
};
let authorizeState: { isPending: boolean; isError: boolean } = {
  isPending: false,
  isError: false,
};
let reconsentState: { isPending: boolean; isError: boolean } = {
  isPending: false,
  isError: false,
};
let deleteState: { isPending: boolean; isError: boolean } = {
  isPending: false,
  isError: false,
};
jest.mock("@/controllers/API/queries/microsoft", () => ({
  useDeleteMicrosoftConnectionSlot: jest.fn(() => ({
    ...deleteState,
    mutate: mutateDelete,
  })),
  useGetMicrosoftConnectionSlot: jest.fn(() => ({
    data: slotData,
    refetch: refetchSlot,
  })),
  usePostMicrosoftAuthorize: jest.fn(() => ({
    ...authorizeState,
    mutate: mutateAuthorize,
  })),
  usePostMicrosoftReconsent: jest.fn(() => ({
    ...reconsentState,
    mutate: mutateReconsent,
  })),
}));

jest.mock("@/components/ui/button", () => ({
  Button: ({
    children,
    loading,
    ...props
  }: React.ButtonHTMLAttributes<HTMLButtonElement> & {
    loading?: boolean;
    children: ReactNode;
  }) => <button {...props}>{loading ? "Connecting" : children}</button>,
}));

const renderComponent = ({
  handleOnNewValue = jest.fn(),
  value = "default",
}: {
  handleOnNewValue?: jest.Mock;
  value?: unknown;
} = {}) =>
  render(
    <MicrosoftGraphConnectionComponent
      value={value as string}
      handleOnNewValue={handleOnNewValue}
      id="microsoft_connection_slot"
      editNode={true}
      disabled={false}
    />,
  );

describe("MicrosoftGraphConnectionComponent", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    slotData = { ok: true, data: { connected: false } };
    authorizeState = { isPending: false, isError: false };
    reconsentState = { isPending: false, isError: false };
    deleteState = { isPending: false, isError: false };
    refetchSlot.mockResolvedValue({ data: slotData });
    jest.spyOn(window, "open").mockReturnValue(null);
    window.history.pushState({}, "", "/flow/flow-1?x=1#canvas");
  });

  it("shows Not connected when slot is missing", () => {
    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("microsoft-graph-connection-status"),
    ).toHaveTextContent("Not connected");
    expect(
      screen.getByTestId("microsoft-graph-connection-authorized-apps"),
    ).toHaveTextContent("No Microsoft applications authorized yet.");
    expect(
      screen.getByRole("button", { name: "Connect Microsoft" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Disconnect" }),
    ).not.toBeInTheDocument();
  });

  it("emits active slot status as a safe runtime connection object", () => {
    const handleOnNewValue = jest.fn();
    slotData = {
      ok: true,
      status: "active",
      connection_id: "mconn_123",
      tenant_id: "tenant-1",
      email: "tester@example.com",
      granted_scopes: ["Files.Read.All"],
      authorized_applications: ["excel"],
      expires_at: "2026-01-01T00:00:00Z",
    };

    renderComponent({ handleOnNewValue });

    expect(handleOnNewValue.mock.calls.at(-1)?.[0]).toEqual({
      value: "default",
      connection: {
        connection_slot: "default",
        connection_id: "mconn_123",
        tenant_id: "tenant-1",
        status: "active",
        email: "tester@example.com",
        granted_scopes: ["Files.Read.All"],
        authorized_applications: ["excel"],
        expires_at: "2026-01-01T00:00:00Z",
      },
    });
  });

  it("emits missing slot status as a controlled missing connection object", () => {
    const handleOnNewValue = jest.fn();
    slotData = {
      ok: true,
      status: "missing",
      connection_id: null,
      authorized_applications: [],
    };

    renderComponent({ handleOnNewValue });

    expect(handleOnNewValue.mock.calls.at(-1)?.[0]).toEqual({
      value: "default",
      connection: {
        connection_slot: "default",
        status: "missing",
        connection_id: null,
        authorized_applications: [],
      },
    });
  });

  it("does not emit or render token-like fields from status responses", () => {
    const handleOnNewValue = jest.fn();
    slotData = {
      ok: true,
      status: "active",
      connection_id: "mconn_123",
      authorized_applications: ["excel"],
      access_token: "secret-access",
      refresh_token: "secret-refresh",
      encrypted_refresh_token: "secret-encrypted-refresh",
      client_secret: "secret-client",
      authorization_code: "secret-code",
      connector_api_key: "secret-key",
      headers: { Authorization: "Bearer secret-header" },
      bearer: "Bearer secret-bearer",
      data: { access_token: "nested-secret-access" },
    };

    const { container } = renderComponent({ handleOnNewValue });
    const payloadText = JSON.stringify(handleOnNewValue.mock.calls.at(-1)?.[0]);

    for (const forbidden of [
      "access_token",
      "refresh_token",
      "encrypted_refresh_token",
      "client_secret",
      "authorization_code",
      "connector_api_key",
      "headers",
      "Authorization",
      "bearer",
      "secret-access",
      "secret-refresh",
      "secret-encrypted-refresh",
      "secret-client",
      "secret-code",
      "secret-key",
      "secret-header",
      "secret-bearer",
      "nested-secret-access",
    ]) {
      expect(payloadText).not.toContain(forbidden);
      expect(container).not.toHaveTextContent(forbidden);
    }
  });

  it.each([
    ["string slot value", "default"],
    [
      "submitted payload value with missing connection",
      { value: "default", connection: { status: "missing" } },
    ],
    ["legacy connection slot value", { connection_slot: "default" }],
  ])("renders and emits a safe payload for %s", (_label, value) => {
    const handleOnNewValue = jest.fn();
    slotData = {
      ok: true,
      status: "active",
      connection_id: "connection-1",
      email: "user@example.com",
      authorized_applications: ["outlook_mail"],
      access_token: "root-secret-token",
      refresh_token: "secret-refresh",
      encrypted_refresh_token: "encrypted-secret",
      client_secret: "client-secret",
      connector_api_key: "secret-key",
      data: {
        connected: true,
        access_token: "nested-secret-token",
      },
    };

    expect(() => renderComponent({ handleOnNewValue, value })).not.toThrow();

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    const emittedPayload = handleOnNewValue.mock.calls.at(-1)?.[0];
    expect(emittedPayload.value).toBe("default");
    expect(JSON.stringify(emittedPayload)).not.toMatch(
      /access_token|refresh_token|encrypted_refresh_token|client_secret|connector_api_key|root-secret-token|secret-refresh|encrypted-secret|client-secret|secret-key|nested-secret-token/,
    );
  });

  it.each(["pending", "unknown"])(
    "renders a generic Connected label for active placeholder email %s",
    (email) => {
      slotData = {
        ok: true,
        status: "active",
        connection_id: "mconn_123",
        email,
        authorized_applications: [],
      };

      renderComponent();

      expect(screen.queryByText(`${email} connected`)).not.toBeInTheDocument();
      expect(
        screen.getByTestId("microsoft-graph-connection-status"),
      ).toHaveTextContent("Connected");
      expect(
        screen.queryByTestId("microsoft-graph-connection-identity"),
      ).not.toBeInTheDocument();
      expect(screen.queryByText(email)).not.toBeInTheDocument();
      expect(
        screen.getByTestId("microsoft-graph-connection-authorized-apps"),
      ).toHaveTextContent(
        "Connected. No application-specific permissions reported yet.",
      );
    },
  );

  it("falls back to a displayable lower-priority identity when email is a placeholder", () => {
    slotData = {
      ok: true,
      status: "active",
      connection_id: "mconn_123",
      email: "pending",
      user_principal_name: "user@example.com",
      authorized_applications: [],
    };

    renderComponent();

    expect(screen.queryByText("pending connected")).not.toBeInTheDocument();
    expect(
      screen.getByTestId("microsoft-graph-connection-identity"),
    ).toHaveTextContent("user@example.com");
  });

  it("renders a generic Connected label for active empty email", () => {
    slotData = {
      ok: true,
      status: "active",
      connection_id: "mconn_123",
      email: "",
      authorized_applications: [],
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-status"),
    ).toHaveTextContent("Connected");
    expect(
      screen.queryByTestId("microsoft-graph-connection-identity"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(" connected")).not.toBeInTheDocument();
  });

  it("shows a pending connection label without rendering placeholder identity", () => {
    slotData = {
      ok: true,
      status: "pending",
      connection_id: "mconn_pending",
      email: "pending",
      authorized_applications: [],
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-status"),
    ).toHaveTextContent("Connecting Microsoft...");
    expect(
      screen.queryByTestId("microsoft-graph-connection-identity"),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("pending connected")).not.toBeInTheDocument();
  });

  it("shows flat active response email as connected", () => {
    slotData = {
      ok: true,
      status: "active",
      connection_id: "connection-1",
      email: "user@example.com",
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-identity"),
    ).toHaveTextContent("user@example.com");
    expect(
      screen.getByRole("button", { name: "Refresh permissions" }),
    ).toBeInTheDocument();
  });

  it("shows Not connected for flat missing response", () => {
    slotData = { ok: true, status: "missing" };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-status"),
    ).toHaveTextContent("Not connected");
    expect(
      screen.queryByTestId("microsoft-graph-connection-identity"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Connect Microsoft" }),
    ).toBeInTheDocument();
  });

  it("renders flat application labels from backend-provided applications only", () => {
    slotData = {
      ok: true,
      status: "active",
      connection_id: "connection-1",
      email: "tester@example.com",
      authorized_applications: ["outlook", "calendar"],
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-status"),
    ).toHaveTextContent("Connected");
    expect(
      screen.getByTestId("microsoft-graph-connection-identity"),
    ).toHaveTextContent("tester@example.com");
    expect(
      screen.queryByText("tester@example.com connected"),
    ).not.toBeInTheDocument();
    expect(
      screen.getByTestId("microsoft-graph-connection-authorized-apps"),
    ).toHaveTextContent("Authorized: Outlook, Calendar");
    expect(screen.queryByText(/Power BI/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Fabric/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Dataverse/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Dynamics/)).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Refresh permissions" }),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Disconnect" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Reconnect Microsoft" }),
    ).not.toBeInTheDocument();
  });

  it("wraps a long Microsoft external-user UPN identity separately from status", () => {
    const externalUserUpn =
      "peter_926_live.cn#EXT#@peter926live.onmicrosoft.com";
    slotData = {
      ok: true,
      status: "active",
      connection_id: "mconn_123",
      email: externalUserUpn,
      authorized_applications: [],
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-status"),
    ).toHaveTextContent("Connected");
    expect(
      screen.getByTestId("microsoft-graph-connection-identity"),
    ).toHaveTextContent(externalUserUpn);
    expect(
      screen.queryByText(`${externalUserUpn} connected`),
    ).not.toBeInTheDocument();
    expect(
      screen.getByTestId("microsoft-graph-connection-identity"),
    ).toHaveClass("[overflow-wrap:anywhere]");
    expect(
      screen.getByTestId("microsoft-graph-connection-authorized-apps"),
    ).toHaveTextContent(
      "Connected. No application-specific permissions reported yet.",
    );
  });

  it("renders a neutral connected message when no applications are reported", () => {
    slotData = {
      ok: true,
      status: "active",
      connection_id: "mconn_123",
      email: "tester@example.com",
      authorized_applications: [],
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-identity"),
    ).toBeInTheDocument();
    expect(
      screen.getByTestId("microsoft-graph-connection-authorized-apps"),
    ).toHaveTextContent(
      "Connected. No application-specific permissions reported yet.",
    );
    expect(
      screen.queryByText(
        "Authorized: Outlook, Calendar, OneDrive, PowerPoint, Power BI, Fabric, Dataverse, Dynamics",
      ),
    ).not.toBeInTheDocument();
    expect(screen.queryByText(/Power BI/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Fabric/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Dataverse/)).not.toBeInTheDocument();
    expect(screen.queryByText(/Dynamics/)).not.toBeInTheDocument();
  });

  it("keeps long authorized application labels wrapped inside the card", () => {
    slotData = {
      ok: true,
      status: "active",
      connection_id: "mconn_123",
      email: "tester@example.com",
      authorized_applications: [
        "extremely_long_custom_microsoft_application_name_without_spaces_for_layout_regression",
      ],
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-authorized-apps"),
    ).toHaveTextContent(
      "Authorized: extremely_long_custom_microsoft_application_name_without_spaces_for_layout_regression",
    );
    expect(
      screen.getByTestId("microsoft-graph-connection-authorized-apps"),
    ).toHaveClass("min-w-0", "break-words");
    expect(screen.getByTestId("microsoft-graph-connection")).toHaveClass(
      "w-full",
    );
    expect(
      screen.getByTestId("microsoft-graph-connection-actions"),
    ).toHaveClass("flex", "w-full", "flex-wrap", "gap-2");
    expect(screen.queryByText(/Power BI/)).not.toBeInTheDocument();
  });

  it("wraps action buttons to prevent horizontal overflow", () => {
    slotData = {
      ok: true,
      status: "active",
      connection_id: "connection-1",
      email: "tester@example.com",
      authorized_applications: ["outlook"],
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-actions"),
    ).toHaveClass("flex-wrap");
  });

  it("keeps nested legacy connected shape working", () => {
    slotData = {
      ok: true,
      data: {
        connected: true,
        email: "legacy@example.com",
        authorized_applications: ["outlook_mail", "power_bi", "fabric"],
      },
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-identity"),
    ).toBeInTheDocument();
    expect(
      screen.getByText("Authorized: Outlook, Power BI, Fabric"),
    ).toBeInTheDocument();
  });

  it("opens a blank authorization tab synchronously before authorize resolves", () => {
    mutateAuthorize.mockImplementation(jest.fn());

    renderComponent();
    fireEvent.click(screen.getByRole("button", { name: "Connect Microsoft" }));

    expect(window.open).toHaveBeenCalledWith("", "_blank");
    expect(mutateAuthorize).toHaveBeenCalledWith(
      { flow_id: "flow-1", return_url: `${window.location.origin}/flow/flow-1?x=1#canvas` },
      expect.any(Object),
    );
  });

  it.each([
    ["root", { authorization_url: "/oauth/start" }],
    ["nested", { data: { authorization_url: "/oauth/nested" } }],
  ])(
    "calls authorize endpoint and navigates opened tab for %s authorization URL with canvas return path",
    (_shape, response) => {
      const popup = {
        closed: false,
        close: jest.fn(),
        document: { title: "", body: { innerHTML: "" } },
        location: { href: "" },
        opener: {},
      } as unknown as Window;
      jest.mocked(window.open).mockReturnValue(popup);
      const eventListener = jest.fn();
      window.addEventListener(
        "langflow:microsoft-authorization",
        eventListener,
      );
      mutateAuthorize.mockImplementation((_payload, callbacks) =>
        callbacks.onSuccess(response),
      );

      renderComponent();
      fireEvent.click(
        screen.getByRole("button", { name: "Connect Microsoft" }),
      );

      const authorizationUrl =
        "authorization_url" in response
          ? response.authorization_url
          : response.data.authorization_url;
      expect(mutateAuthorize).toHaveBeenCalledWith(
        { flow_id: "flow-1", return_url: `${window.location.origin}/flow/flow-1?x=1#canvas` },
        expect.any(Object),
      );
      expect(eventListener).toHaveBeenCalledWith(
        expect.objectContaining({ detail: { authorizationUrl } }),
      );
      expect(popup.location.href).toBe(authorizationUrl);
      expect(window.open).toHaveBeenCalledWith("", "_blank");
      expect(window.open).not.toHaveBeenCalledWith(
        authorizationUrl,
        "_blank",
        "noopener,noreferrer",
      );
      expect(refetchSlot).toHaveBeenCalled();
      window.removeEventListener(
        "langflow:microsoft-authorization",
        eventListener,
      );
    },
  );

  it("falls back to opening the authorization URL when the placeholder tab is blocked", () => {
    jest
      .mocked(window.open)
      .mockReturnValueOnce(null)
      .mockReturnValueOnce({} as Window);
    mutateAuthorize.mockImplementation((_payload, callbacks) =>
      callbacks.onSuccess({
        authorization_url: "https://login.microsoftonline.com/oauth",
      }),
    );

    renderComponent();
    fireEvent.click(screen.getByRole("button", { name: "Connect Microsoft" }));

    expect(window.open).toHaveBeenNthCalledWith(1, "", "_blank");
    expect(window.open).toHaveBeenNthCalledWith(
      2,
      "https://login.microsoftonline.com/oauth",
      "_blank",
      "noopener,noreferrer",
    );
  });

  it("stops loading, closes the placeholder, and renders a stable message when authorize returns no authorization URL", () => {
    const popup = {
      closed: false,
      close: jest.fn(),
      document: { title: "", body: { innerHTML: "" } },
      location: { href: "" },
      opener: {},
    } as unknown as Window;
    jest.mocked(window.open).mockReturnValue(popup);
    mutateAuthorize.mockImplementation((_payload, callbacks) =>
      callbacks.onSuccess({ ok: true, status: "active" }),
    );

    renderComponent();
    fireEvent.click(screen.getByRole("button", { name: "Connect Microsoft" }));

    expect(
      screen.getByText(
        "Microsoft connection is active, but no OAuth redirect is required.",
      ),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Connect Microsoft" }),
    ).toBeInTheDocument();
    expect(popup.close).toHaveBeenCalled();
  });

  it("closes the placeholder and surfaces missing live OAuth client configuration without rendering secrets", () => {
    const popup = {
      closed: false,
      close: jest.fn(),
      document: { title: "", body: { innerHTML: "" } },
      location: { href: "" },
      opener: {},
    } as unknown as Window;
    jest.mocked(window.open).mockReturnValue(popup);
    mutateAuthorize.mockImplementation((_payload, callbacks) =>
      callbacks.onError({
        response: {
          data: {
            detail:
              "invalid Microsoft settings: client_id/client_secret/redirect_uri missing; secret-value",
          },
        },
      }),
    );

    renderComponent();
    fireEvent.click(screen.getByRole("button", { name: "Connect Microsoft" }));

    expect(
      screen.getByText(
        "Microsoft live OAuth is not configured. Missing client_id/client_secret/redirect_uri.",
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/secret-value/)).not.toBeInTheDocument();
    expect(popup.close).toHaveBeenCalled();
  });

  it("uses reconsent for refreshing permissions when active", () => {
    slotData = {
      ok: true,
      data: { connected: true, email: "user@example.com" },
    };

    renderComponent();
    fireEvent.click(
      screen.getByRole("button", { name: "Refresh permissions" }),
    );

    expect(mutateReconsent).toHaveBeenCalledTimes(1);
    expect(mutateReconsent).toHaveBeenCalledWith(
      { flow_id: "flow-1", return_url: `${window.location.origin}/flow/flow-1?x=1#canvas` },
      expect.any(Object),
    );
    expect(
      screen.queryByRole("button", { name: "Reconnect Microsoft" }),
    ).not.toBeInTheDocument();
  });

  it("uses delete endpoint to disconnect", () => {
    slotData = {
      ok: true,
      data: { connected: true, email: "user@example.com" },
    };

    renderComponent();
    fireEvent.click(screen.getByRole("button", { name: "Disconnect" }));

    expect(mutateDelete).toHaveBeenCalledWith(undefined);
  });

  it("shows Connecting and Connection failed states", () => {
    authorizeState = { isPending: true, isError: false };
    const { rerender } = renderComponent();

    expect(
      screen.getByRole("button", { name: "Connecting" }),
    ).toBeInTheDocument();

    authorizeState = { isPending: false, isError: true };
    rerender(
      <MicrosoftGraphConnectionComponent
        value="default"
        handleOnNewValue={jest.fn()}
        id="microsoft_connection_slot"
        editNode={true}
        disabled={false}
      />,
    );

    expect(
      screen.getByRole("button", { name: "Connection failed" }),
    ).toBeInTheDocument();
  });

  it("emits a safe runtime connection with connection_id while keeping value slot-only", () => {
    const handleOnNewValue = jest.fn();
    slotData = {
      ok: true,
      status: "active",
      connection_id: "connection-1",
      tenant_id: "tenant-1",
      email: "user@example.com",
      granted_scopes: ["User.Read"],
      authorized_applications: ["excel"],
      expires_at: "2026-01-01T00:00:00Z",
      access_token: "root-secret-token",
      refresh_token: "secret-refresh",
      encrypted_refresh_token: "encrypted-secret",
      client_secret: "client-secret",
      connector_api_key: "secret-key",
      code: "oauth-code",
      authorization_code: "oauth-authorization-code",
      authorization_header: "Bearer token-value",
      data: {
        connected: true,
        email: "nested@example.com",
        access_token: "nested-secret-token",
      },
    };

    const secretValues = [
      "root-secret-token",
      "secret-refresh",
      "encrypted-secret",
      "client-secret",
      "secret-key",
      "oauth-code",
      "oauth-authorization-code",
      "Bearer token-value",
      "nested-secret-token",
    ];

    const { container } = renderComponent({ handleOnNewValue });

    const emittedPayload = handleOnNewValue.mock.calls.at(-1)?.[0];
    for (const secretValue of secretValues) {
      expect(container).not.toHaveTextContent(secretValue);
    }
    expect(emittedPayload.value).toBe("default");
    expect(emittedPayload.connection).toEqual({
      connection_slot: "default",
      connection_id: "connection-1",
      tenant_id: "tenant-1",
      status: "active",
      email: "user@example.com",
      granted_scopes: ["User.Read"],
      authorized_applications: ["excel"],
      expires_at: "2026-01-01T00:00:00Z",
    });
    expect(JSON.stringify(emittedPayload)).not.toMatch(
      /access_token|refresh_token|encrypted_refresh_token|client_secret|connector_api_key|authorization_code|oauth-code|Bearer token-value|root-secret-token|nested-secret-token/,
    );
  });

  it("emits a controlled missing runtime connection for disconnected slots", () => {
    const handleOnNewValue = jest.fn();
    slotData = { ok: true, status: "missing" };

    renderComponent({ handleOnNewValue });

    expect(handleOnNewValue.mock.calls.at(-1)?.[0]).toEqual({
      value: "default",
      connection: {
        connection_slot: "default",
        status: "missing",
        connection_id: null,
        authorized_applications: [],
      },
    });
  });

  it("emits the initial loading payload at most once across same-payload rerenders", () => {
    const handleOnNewValue = jest.fn();
    slotData = undefined;

    const { rerender } = renderComponent({ handleOnNewValue });

    expect(handleOnNewValue).toHaveBeenCalledTimes(1);
    expect(handleOnNewValue).toHaveBeenLastCalledWith(
      {
        value: "default",
        connection: {
          connection_slot: "default",
          status: "missing",
          connection_id: null,
          authorized_applications: [],
        },
      },
      { skipSnapshot: true },
    );

    rerender(
      <MicrosoftGraphConnectionComponent
        value="default"
        handleOnNewValue={handleOnNewValue}
        id="microsoft_connection_slot"
        editNode={true}
        disabled={false}
      />,
    );

    expect(handleOnNewValue).toHaveBeenCalledTimes(1);
  });

  it("deduplicates identical payload emissions across new handlers and uses latest handler for slot changes", () => {
    const consoleErrorSpy = jest
      .spyOn(console, "error")
      .mockImplementation(jest.fn());
    slotData = { ok: true, status: "missing" };
    const handlers = [jest.fn(), jest.fn(), jest.fn(), jest.fn()];

    const createElement = (handleOnNewValue: jest.Mock) => (
      <MicrosoftGraphConnectionComponent
        value="default"
        handleOnNewValue={handleOnNewValue}
        id="microsoft_connection_slot"
        editNode={true}
        disabled={false}
      />
    );

    const { rerender } = render(createElement(handlers[0]));

    expect(handlers[0]).toHaveBeenCalledTimes(1);
    expect(handlers[0]).toHaveBeenLastCalledWith(
      {
        value: "default",
        connection: {
          connection_slot: "default",
          status: "missing",
          connection_id: null,
          authorized_applications: [],
        },
      },
      { skipSnapshot: true },
    );

    rerender(createElement(handlers[1]));
    rerender(createElement(handlers[2]));

    expect(
      handlers.reduce(
        (callCount, handler) => callCount + handler.mock.calls.length,
        0,
      ),
    ).toBe(1);

    slotData = {
      ok: true,
      status: "active",
      connection_id: "connection-1",
      tenant_id: "tenant-1",
      email: "user@example.com",
      granted_scopes: ["User.Read"],
      authorized_applications: ["outlook_mail"],
      expires_at: "2026-01-01T00:00:00Z",
      access_token: "secret-token",
    };

    rerender(createElement(handlers[3]));

    expect(handlers[3]).toHaveBeenCalledTimes(1);
    expect(handlers[3]).toHaveBeenLastCalledWith(
      {
        value: "default",
        connection: {
          connection_slot: "default",
          connection_id: "connection-1",
          tenant_id: "tenant-1",
          status: "active",
          email: "user@example.com",
          granted_scopes: ["User.Read"],
          authorized_applications: ["outlook_mail"],
          expires_at: "2026-01-01T00:00:00Z",
        },
      },
      { skipSnapshot: true },
    );
    expect(
      handlers.reduce(
        (callCount, handler) => callCount + handler.mock.calls.length,
        0,
      ),
    ).toBe(2);
    expect(JSON.stringify(handlers[3].mock.calls.at(-1)?.[0])).not.toContain(
      "secret-token",
    );
    expect(
      consoleErrorSpy.mock.calls.some((call) =>
        call.some((item) =>
          String(item).match(/maximum update depth|not wrapped in act/i),
        ),
      ),
    ).toBe(false);

    consoleErrorSpy.mockRestore();
  });

  it("does not emit again when the serialized payload is already the current value", () => {
    const handleOnNewValue = jest.fn();
    slotData = undefined;

    render(
      <MicrosoftGraphConnectionComponent
        value={{
          value: "default",
          connection: {
            connection_slot: "default",
            status: "missing",
            connection_id: null,
            authorized_applications: [],
          },
        }}
        handleOnNewValue={handleOnNewValue}
        id="microsoft_connection_slot"
        editNode={true}
        disabled={false}
      />,
    );

    expect(handleOnNewValue).not.toHaveBeenCalled();
  });

  it("polls the slot while authorization is in progress and stops after the slot connects", () => {
    jest.useFakeTimers();
    const popup = {
      closed: false,
      close: jest.fn(),
      document: { title: "", body: { innerHTML: "" } },
      location: { href: "" },
      opener: {},
    } as unknown as Window;
    jest.mocked(window.open).mockReturnValue(popup);
    mutateAuthorize.mockImplementation((_payload, callbacks) =>
      callbacks.onSuccess({ authorization_url: "/oauth/start" }),
    );

    const { rerender } = renderComponent();
    fireEvent.click(screen.getByRole("button", { name: "Connect Microsoft" }));

    const initialRefetchCount = refetchSlot.mock.calls.length;
    jest.advanceTimersByTime(2000);
    expect(refetchSlot.mock.calls.length).toBeGreaterThan(initialRefetchCount);

    slotData = {
      ok: true,
      data: { connected: true, email: "user@example.com" },
    };
    rerender(
      <MicrosoftGraphConnectionComponent
        value="default"
        handleOnNewValue={jest.fn()}
        id="microsoft_connection_slot"
        editNode={true}
        disabled={false}
      />,
    );
    const connectedRefetchCount = refetchSlot.mock.calls.length;
    jest.advanceTimersByTime(2000);
    expect(refetchSlot.mock.calls.length).toBe(connectedRefetchCount);
    jest.useRealTimers();
  });

  it("shows Not connected for shared-flow users without slot bindings", () => {
    slotData = {
      ok: true,
      data: { connected: false, connection_slot: "default" },
    };

    renderComponent();

    expect(
      screen.getByTestId("microsoft-graph-connection-status"),
    ).toHaveTextContent("Not connected");
  });
});
