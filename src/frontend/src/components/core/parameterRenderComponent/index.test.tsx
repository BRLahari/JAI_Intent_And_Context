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
  default: ({ connectionLink }: { connectionLink?: string }) => (
    <div data-testid="custom-connection">
      Generic connection {connectionLink ? `(${connectionLink})` : ""}
    </div>
  ),
}));

const microsoftGraphConnectionFixture = {
  id: "MicrosoftGraphConnection-nMBFw",
  type: "genericNode",
  data: {
    type: "MicrosoftGraphConnection",
    node: {
      name: "MicrosoftGraphConnection",
      display_name: "Microsoft Graph Connection",
      metadata: {
        module:
          "lfx.components.microsoft.graph_connection.connector_service_info.MicrosoftGraphConnection",
        keywords: ["microsoft", "graph", "connection", "oauth"],
      },
      field_order: ["connection_slot"],
      template: {
        _type: "Component",
        connection_slot: {
          type: "connect",
          name: "connection_slot",
          options: [{ name: "default", icon: "Microsoft", link: "" }],
        },
      },
    },
  },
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

const renderConnectionSlot = ({
  nodeClass,
  nodeId = "test-node-id",
  name = "connection_slot",
  templateData = { type: "connect", name: "connection_slot" },
}: {
  nodeClass: Parameters<typeof ParameterRenderComponent>[0]["nodeClass"];
  nodeId?: string;
  name?: string;
  templateData?: Parameters<typeof ParameterRenderComponent>[0]["templateData"];
}) => {
  return render(
    <ParameterRenderComponent
      {...baseProps}
      nodeId={nodeId}
      name={name}
      templateData={templateData}
      nodeClass={nodeClass}
    />,
  );
};

describe("ParameterRenderComponent", () => {
  it("renders MicrosoftGraphConnectionComponent for the exported Microsoft Graph Connection node shape", () => {
    renderConnectionSlot({
      nodeClass: microsoftGraphConnectionFixture.data.node,
      nodeId: microsoftGraphConnectionFixture.id,
      templateData:
        microsoftGraphConnectionFixture.data.node.template.connection_slot,
    });

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    expect(screen.getByText("Connect Microsoft")).toBeInTheDocument();
    expect(screen.queryByTestId("custom-connection")).not.toBeInTheDocument();
    expect(screen.queryByText("Generic connection")).not.toBeInTheDocument();
  });

  it("does not rely on the exported Graph connection option's empty generic link", () => {
    renderConnectionSlot({
      nodeClass: microsoftGraphConnectionFixture.data.node,
      nodeId: microsoftGraphConnectionFixture.id,
      templateData:
        microsoftGraphConnectionFixture.data.node.template.connection_slot,
    });

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    expect(screen.queryByText("Generic connection")).not.toBeInTheDocument();
  });

  it.each([
    ["Excel", "Excel-nMBFw", "Microsoft Excel"],
    ["Power BI", "PowerBI-nMBFw", "Microsoft Power BI"],
  ])(
    "falls back to CustomConnectionComponent for %s-style node classes with connection_slot",
    (_label, nodeId, displayName) => {
      renderConnectionSlot({
        nodeId,
        nodeClass: {
          name: displayName.replaceAll(" ", ""),
          display_name: displayName,
          description: `${displayName} component`,
          template: {},
          metadata: {
            keywords: ["microsoft", "connection"],
          },
        },
      });

      expect(screen.getByTestId("custom-connection")).toBeInTheDocument();
      expect(
        screen.queryByTestId("microsoft-graph-connection"),
      ).not.toBeInTheDocument();
    },
  );

  it("falls back to CustomConnectionComponent for legacy non-Graph Microsoft components with microsoft_connection_slot", () => {
    renderConnectionSlot({
      name: "microsoft_connection_slot",
      templateData: { type: "connect", name: "microsoft_connection_slot" },
      nodeClass: {
        name: "SomeMicrosoftAppComponent",
        description: "Microsoft App Component",
        template: {},
        display_name: "Microsoft App Component",
        documentation: "Microsoft app component documentation",
      },
    });

    expect(screen.getByTestId("custom-connection")).toBeInTheDocument();
    expect(
      screen.queryByTestId("microsoft-graph-connection"),
    ).not.toBeInTheDocument();
  });

  it("renders MicrosoftGraphConnectionComponent for legacy microsoft_connection_slot only when node identity is MicrosoftGraphConnection", () => {
    renderConnectionSlot({
      nodeId: microsoftGraphConnectionFixture.id,
      name: "microsoft_connection_slot",
      templateData: { type: "connect", name: "microsoft_connection_slot" },
      nodeClass: microsoftGraphConnectionFixture.data.node,
    });

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("custom-connection")).not.toBeInTheDocument();
  });
});
