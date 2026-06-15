import { render, screen } from "@testing-library/react";

jest.mock("nanoid", () => ({ nanoid: () => "test-id" }));
import { ParameterRenderComponent } from ".";

jest.mock("./components/microsoftGraphConnectionComponent", () => ({
  __esModule: true,
  default: () => (
    <div data-testid="microsoft-graph-connection">Connect Microsoft</div>
  ),
}));

jest.mock("@/customization/components/custom-connectionComponent", () => ({
  __esModule: true,
  default: () => <div data-testid="custom-connection">Generic connection</div>,
}));

const microsoftGraphConnectionSlotTemplate = {
  _input_type: "ConnectionInput",
  advanced: false,
  button_metadata: {
    icon: "Microsoft",
    variant: "primary",
  },
  display_name: "Microsoft Connection",
  dynamic: false,
  helper_text: "Connection slot/alias only; tokens stay in connector storage.",
  info: "",
  name: "connection_slot",
  options: [{ icon: "Microsoft", link: "", name: "default" }],
  override_skip: false,
  placeholder: "",
  required: false,
  search_category: [],
  show: true,
  title_case: false,
  tool_mode: false,
  trace_as_metadata: true,
  track_in_telemetry: false,
  type: "connect",
  value: "default",
};

const microsoftGraphConnectionNodeClass = {
  name: "MicrosoftGraphConnection",
  description:
    "Connect Microsoft Graph for this flow without storing tokens in flow JSON.",
  template: {
    _type: "Component",
    connection_slot: microsoftGraphConnectionSlotTemplate,
  },
  display_name: "Microsoft Graph Connection",
  documentation: "docs/docs/Components/microsoft-connector-service.md",
  icon: "Microsoft",
};

const baseProps = {
  handleOnNewValue: jest.fn(),
  nodeId: "test-node-id",
  templateValue: "default",
  editNode: false,
  showParameter: true,
  inspectionPanel: false,
  handleNodeClass: jest.fn(),
  disabled: false,
};

describe("ParameterRenderComponent", () => {
  it("renders MicrosoftGraphConnectionComponent for index-like Microsoft Graph connection metadata", () => {
    render(
      <ParameterRenderComponent
        {...baseProps}
        name="connection_slot"
        templateData={microsoftGraphConnectionSlotTemplate}
        nodeClass={microsoftGraphConnectionNodeClass}
      />,
    );

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    expect(screen.getByText("Connect Microsoft")).toBeInTheDocument();
    expect(screen.queryByTestId("custom-connection")).not.toBeInTheDocument();
    expect(screen.queryByText("Generic connection")).not.toBeInTheDocument();
  });

  it("forces MicrosoftGraphConnectionComponent for Graph node even when input name differs", () => {
    render(
      <ParameterRenderComponent
        {...baseProps}
        name="legacy_slot"
        templateData={{
          ...microsoftGraphConnectionSlotTemplate,
          name: "legacy_slot",
        }}
        nodeClass={microsoftGraphConnectionNodeClass}
      />,
    );

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("custom-connection")).not.toBeInTheDocument();
  });

  it("falls back to CustomConnectionComponent for Microsoft slot names without Graph node identity", () => {
    render(
      <ParameterRenderComponent
        {...baseProps}
        name="microsoft_connection_slot"
        templateData={{ type: "connect", name: "microsoft_connection_slot" }}
        nodeClass={{
          name: "SomeMicrosoftAppComponent",
          description: "Microsoft App Component",
          template: {},
          display_name: "Microsoft App Component",
          documentation: "Microsoft app component documentation",
        }}
      />,
    );

    expect(screen.getByTestId("custom-connection")).toBeInTheDocument();
    expect(
      screen.queryByTestId("microsoft-graph-connection"),
    ).not.toBeInTheDocument();
  });

  it("renders MicrosoftGraphConnectionComponent for node information metadata identity", () => {
    render(
      <ParameterRenderComponent
        {...baseProps}
        name="connection_slot"
        templateData={microsoftGraphConnectionSlotTemplate}
        nodeClass={{
          name: "GenericConnectionNode",
          description: "Generic connection node",
          template: {},
          display_name: "Generic Connection Node",
          documentation: "Generic connection node documentation",
        }}
        nodeInformationMetadata={
          {
            flowId: "flow-id",
            nodeType: "node-type",
            flowName: "flow-name",
            isAuth: false,
            variableName: "variable-name",
            metadata: { connection_kind: "microsoft_graph" },
          } as Parameters<
            typeof ParameterRenderComponent
          >[0]["nodeInformationMetadata"]
        }
      />,
    );

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("custom-connection")).not.toBeInTheDocument();
  });
});
