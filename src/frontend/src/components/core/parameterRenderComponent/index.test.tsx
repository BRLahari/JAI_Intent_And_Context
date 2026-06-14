import { render, screen } from "@testing-library/react";

jest.mock("nanoid", () => ({ nanoid: () => "test-id" }));
import { ParameterRenderComponent } from ".";

jest.mock("./components/microsoftGraphConnectionComponent", () => ({
  __esModule: true,
  default: () => <div data-testid="microsoft-graph-connection" />,
}));

jest.mock("@/customization/components/custom-connectionComponent", () => ({
  __esModule: true,
  default: () => <div data-testid="custom-connection" />,
}));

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
  it("renders MicrosoftGraphConnectionComponent for the Microsoft Graph connection slot", () => {
    render(
      <ParameterRenderComponent
        {...baseProps}
        name="connection_slot"
        templateData={{ type: "connect", name: "connection_slot" }}
        nodeClass={{
          name: "MicrosoftGraphConnection",
          description: "Microsoft Graph Connection",
          template: {},
          display_name: "Microsoft Graph Connection",
          documentation: "Microsoft Graph connection documentation",
        }}
      />,
    );

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("custom-connection")).not.toBeInTheDocument();
  });

  it("keeps rendering MicrosoftGraphConnectionComponent for app connection slot inputs", () => {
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

    expect(
      screen.getByTestId("microsoft-graph-connection"),
    ).toBeInTheDocument();
    expect(screen.queryByTestId("custom-connection")).not.toBeInTheDocument();
  });
});
