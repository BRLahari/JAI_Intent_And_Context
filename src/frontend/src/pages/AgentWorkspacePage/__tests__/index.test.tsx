import {
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import AgentWorkspacePage from "../index";

const mockNavigate = jest.fn();
const mockSetCurrentFlow = jest.fn();
const mockSetClientId = jest.fn();
const mockGetFlow = jest.fn();
const mockGetCookie = jest.fn();
const mockSetCookie = jest.fn();

const mockGetInputsAndOutputs = jest.fn();

jest.mock("react-router-dom", () => ({
  ...jest.requireActual("react-router-dom"),
  useParams: () => ({ id: "flow-1" }),
}));

jest.mock("uuid", () => ({
  v4: () => "generated-client-id",
}));

jest.mock("@/alerts/displayArea", () => () => <div>Alerts</div>);

jest.mock("@/controllers/API/queries/config/use-get-config", () => ({
  useGetConfig: () => ({}),
}));

jest.mock("@/controllers/API/queries/flows/use-get-flow", () => ({
  useGetFlow: () => ({ mutateAsync: mockGetFlow }),
}));

jest.mock("@/customization/hooks/use-custom-navigate", () => ({
  useCustomNavigate: () => mockNavigate,
}));

jest.mock("@/stores/flowsManagerStore", () => ({
  __esModule: true,
  default: (
    selector: (state: { setCurrentFlow: typeof mockSetCurrentFlow }) => unknown,
  ) =>
    selector({
      setCurrentFlow: mockSetCurrentFlow,
    }),
}));

jest.mock("@/stores/utilityStore", () => ({
  useUtilityStore: (
    selector: (state: { setClientId: typeof mockSetClientId }) => unknown,
  ) =>
    selector({
      setClientId: mockSetClientId,
    }),
}));

jest.mock("@/utils/storeUtils", () => ({
  getInputsAndOutputs: (...args: unknown[]) => mockGetInputsAndOutputs(...args),
}));

jest.mock("@/utils/utils", () => ({
  getCookie: (...args: unknown[]) => mockGetCookie(...args),
  setCookie: (...args: unknown[]) => mockSetCookie(...args),
}));

const publicFlow = {
  id: "flow-1",
  name: "Public Flow",
  access_type: "PUBLIC",
  data: {
    nodes: [
      {
        id: "in-1",
        data: { type: "ChatInput", node: { template: {} } },
      },
      {
        id: "out-1",
        data: { type: "ChatOutput", node: { template: {} } },
      },
    ],
  },
};

describe("AgentWorkspacePage", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockGetCookie.mockReturnValue("existing-client-id");
    mockGetFlow.mockResolvedValue(publicFlow);
    mockGetInputsAndOutputs.mockReturnValue({
      inputs: [{ id: "in-1" }],
      outputs: [{ id: "out-1" }],
    });
  });

  it("follows loading then renders workspace for public flow with IO", async () => {
    render(<AgentWorkspacePage />);

    expect(screen.getByText("Loading workspace...")).toBeInTheDocument();

    await waitFor(() => {
      expect(mockSetCurrentFlow).toHaveBeenCalledWith(publicFlow);
    });

    expect(mockNavigate).not.toHaveBeenCalled();

    await waitFor(() => {
      expect(
        screen.queryByText("Loading workspace..."),
      ).not.toBeInTheDocument();
    });

    expect(await screen.findByText("Alerts")).toBeInTheDocument();
    expect(document.title).toBe("Public Flow · Agent Workspace");

    const layoutRow = screen.getByTestId("agent-workspace-layout-row");
    const sidebar = layoutRow.querySelector("aside");
    const rightColumn = screen.getByTestId("agent-workspace-right-column");
    const topBar = rightColumn.querySelector("header");

    expect(sidebar).toBeInTheDocument();
    expect(rightColumn.parentElement).toBe(layoutRow);
    expect(sidebar?.parentElement).toBe(layoutRow);
    expect(topBar).toBeInTheDocument();
    expect(topBar?.parentElement).toBe(rightColumn);
    expect(layoutRow.firstElementChild).toBe(sidebar);
  });

  it("initializes a local Default Session without bound run data", async () => {
    render(<AgentWorkspacePage />);

    const defaultSession = await screen.findByRole("button", {
      name: /Default Session/i,
    });

    expect(defaultSession).toHaveAttribute("aria-current", "true");
    expect(defaultSession).not.toHaveAttribute("data-run-id");
    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(screen.getByText("Local session")).toBeInTheDocument();
    expect(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
    ).toBeInTheDocument();
  });

  it("creates and selects a local New run shell with no runId", async () => {
    render(<AgentWorkspacePage />);

    await screen.findByRole("button", { name: /Default Session/i });

    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));

    const newRunSession = (
      await screen.findAllByTestId("workspace-session-item")
    ).find((item) => within(item).queryByText("New run"));

    expect(newRunSession).toBeDefined();

    expect(newRunSession).toHaveAttribute("aria-current", "true");
    expect(newRunSession).not.toHaveAttribute("data-run-id");
    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "New run" }),
    ).toBeInTheDocument();
  });

  it("selects a local session and keeps the workspace prompt-ready", async () => {
    render(<AgentWorkspacePage />);

    await screen.findByRole("button", { name: /Default Session/i });
    fireEvent.click(screen.getByRole("button", { name: "Create new run" }));
    fireEvent.click(screen.getByRole("button", { name: /Default Session/i }));

    expect(
      screen.getByRole("button", { name: /Default Session/i }),
    ).toHaveAttribute("aria-current", "true");
    expect(screen.getByTestId("empty-workspace-session")).toBeInTheDocument();
    expect(
      screen.getByRole("textbox", { name: "Continue run prompt" }),
    ).toBeInTheDocument();
  });

  it("guards duplicate New run clicks while local shell creation is in flight", async () => {
    render(<AgentWorkspacePage />);

    await screen.findByRole("button", { name: /Default Session/i });

    const createButton = screen.getByRole("button", { name: "Create new run" });
    fireEvent.click(createButton);
    fireEvent.click(createButton);

    await waitFor(() => {
      const newRunSessions = screen
        .getAllByTestId("workspace-session-item")
        .filter((item) => within(item).queryByText("New run"));

      expect(newRunSessions).toHaveLength(1);
    });
  });

  it("redirects to home when flow is private", async () => {
    mockGetFlow.mockResolvedValue({ ...publicFlow, access_type: "PRIVATE" });

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/");
    });
  });

  it("redirects to home when flow has no inputs and outputs", async () => {
    mockGetFlow.mockResolvedValue({ ...publicFlow, data: { nodes: [] } });
    mockGetInputsAndOutputs.mockReturnValue({ inputs: [], outputs: [] });

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(mockNavigate).toHaveBeenCalledWith("/");
    });
  });

  it("creates client_id cookie when missing", async () => {
    mockGetCookie.mockReturnValue(undefined);

    render(<AgentWorkspacePage />);

    await waitFor(() => {
      expect(mockSetCookie).toHaveBeenCalledWith(
        "client_id",
        "generated-client-id",
        expect.objectContaining({ sameSite: "strict" }),
      );
      expect(mockSetClientId).toHaveBeenCalledWith("generated-client-id");
    });
  });
});
