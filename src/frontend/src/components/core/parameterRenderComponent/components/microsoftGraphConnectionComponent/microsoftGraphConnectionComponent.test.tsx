import type { ReactNode } from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import MicrosoftGraphConnectionComponent from ".";

const mutateAuthorize = jest.fn();
const mutateReconsent = jest.fn();
const mutateDelete = jest.fn();
let slotData: Record<string, unknown> = {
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
  useGetMicrosoftConnectionSlot: jest.fn(() => ({ data: slotData })),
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

const renderComponent = (handleOnNewValue = jest.fn()) =>
  render(
    <MicrosoftGraphConnectionComponent
      value="default"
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
    window.history.pushState({}, "", "/flow/flow-1?x=1#canvas");
  });

  it("shows Not connected when slot is missing", () => {
    renderComponent();

    expect(screen.getByText("Not connected")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Connect Microsoft" }),
    ).toBeInTheDocument();
  });

  it("shows connected email and authorized application names", () => {
    slotData = {
      ok: true,
      data: {
        connected: true,
        email: "user@example.com",
        authorized_applications: ["outlook_mail", "power_bi", "fabric"],
      },
    };

    renderComponent();

    expect(screen.getByText("user@example.com connected")).toBeInTheDocument();
    expect(
      screen.getByText("Authorized: Outlook, Power BI, Fabric"),
    ).toBeInTheDocument();
  });

  it("calls authorize endpoint and emits authorization navigation event with canvas return path", () => {
    const eventListener = jest.fn();
    window.addEventListener("langflow:microsoft-authorization", eventListener);
    mutateAuthorize.mockImplementation((_payload, callbacks) =>
      callbacks.onSuccess({ authorization_url: "/oauth/start" }),
    );

    renderComponent();
    fireEvent.click(screen.getByRole("button", { name: "Connect Microsoft" }));

    expect(mutateAuthorize).toHaveBeenCalledWith(
      { flow_id: "flow-1", return_path: "/flow/flow-1?x=1#canvas" },
      expect.any(Object),
    );
    expect(eventListener).toHaveBeenCalledWith(
      expect.objectContaining({ detail: { authorizationUrl: "/oauth/start" } }),
    );
    window.removeEventListener(
      "langflow:microsoft-authorization",
      eventListener,
    );
  });

  it("uses reconsent for refresh and reconnect when active", () => {
    slotData = {
      ok: true,
      data: { connected: true, email: "user@example.com" },
    };

    renderComponent();
    fireEvent.click(
      screen.getByRole("button", { name: "Refresh permissions" }),
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Reconnect Microsoft" }),
    );

    expect(mutateReconsent).toHaveBeenCalledTimes(2);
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

  it("does not render forbidden secrets and serializes only the safe slot", () => {
    const handleOnNewValue = jest.fn();
    slotData = {
      ok: true,
      data: {
        connected: true,
        email: "user@example.com",
        access_token: "secret-token",
        refresh_token: "secret-refresh",
        connector_api_key: "secret-key",
      },
    };

    renderComponent(handleOnNewValue);

    expect(screen.queryByText(/secret-/)).not.toBeInTheDocument();
    expect(handleOnNewValue).toHaveBeenLastCalledWith(
      expect.objectContaining({ value: "default" }),
      { skipSnapshot: true },
    );
    expect(handleOnNewValue).toHaveBeenLastCalledWith(
      { value: "default", connection: { connection_slot: "default" } },
      { skipSnapshot: true },
    );
    expect(JSON.stringify(handleOnNewValue.mock.calls.at(-1)?.[0])).not.toMatch(
      /access_token|refresh_token|connector_api_key|connection_id|email|microsoft_connection_slot/,
    );
  });

  it("shows Not connected for shared-flow users without slot bindings", () => {
    slotData = {
      ok: true,
      data: { connected: false, connection_slot: "default" },
    };

    renderComponent();

    expect(screen.getByText("Not connected")).toBeInTheDocument();
  });
});
