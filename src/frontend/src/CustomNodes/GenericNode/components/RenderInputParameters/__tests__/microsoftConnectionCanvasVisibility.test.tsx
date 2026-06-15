import { render, screen } from "@testing-library/react";
import { isCanvasVisible } from "@/CustomNodes/helpers/parameter-filtering";
import componentIndex from "../../../../../../../lfx/src/lfx/_assets/component_index.json";
import RenderInputParameters from "../";
import { computeDisplayHandle, findPrimaryInput } from "../utils";

jest.mock("@/stores/flowStore", () => ({
  __esModule: true,
  default: (selector: (state: { edges: unknown[] }) => unknown) =>
    selector({ edges: [] }),
}));

jest.mock("@/CustomNodes/helpers/get-node-input-colors", () => ({
  getNodeInputColors: () => ["#000000"],
}));

jest.mock("@/CustomNodes/helpers/get-node-input-colors-name", () => ({
  getNodeInputColorsName: () => ["Data"],
}));

jest.mock("../../NodeInputField", () => ({
  __esModule: true,
  default: ({
    title,
    name,
    isPrimaryInput,
    displayHandle,
  }: {
    title: string;
    name: string;
    isPrimaryInput: boolean;
    displayHandle: boolean;
  }) => (
    <div
      data-display-handle={String(displayHandle)}
      data-primary={String(isPrimaryInput)}
      data-testid={`node-input-${name}`}
    >
      {title}
    </div>
  ),
}));

type ComponentIndex = {
  entries: [string, Record<string, MicrosoftTemplateFixture>][];
};

type MicrosoftTemplateField = Parameters<typeof computeDisplayHandle>[0] & {
  advanced?: boolean;
  display_name?: string;
  show?: boolean;
};

type MicrosoftTemplateFixture = {
  display_name: string;
  field_order: string[];
  template: Record<string, MicrosoftTemplateField>;
};

const entries = new Map((componentIndex as ComponentIndex).entries) as Map<
  string,
  Record<string, MicrosoftTemplateFixture>
>;

const microsoftComponents = entries.get("microsoft")!;

const fixtureNames = [
  "MicrosoftExcel",
  "MicrosoftPowerBIOperation",
  "MicrosoftBookingsOperation",
] as const;

const getFixture = (name: (typeof fixtureNames)[number]) => {
  const fixture = microsoftComponents[name];

  if (!fixture) {
    throw new Error(`Missing Microsoft fixture: ${name}`);
  }

  return fixture;
};

const renderFixture = (name: (typeof fixtureNames)[number]) => {
  const fixture = getFixture(name);

  return render(
    <RenderInputParameters
      data={{
        id: `${name}-test-node`,
        type: "genericNode",
        node: {
          ...fixture,
          name,
        },
      }}
      types={{}}
      isToolMode={false}
      showNode={true}
      shownOutputs={[]}
      showHiddenOutputs={false}
    />,
  );
};

describe("Microsoft app template connection canvas fields", () => {
  it.each(fixtureNames)(
    "%s keeps microsoft_connection visible and connection_slot advanced-only",
    (fixtureName) => {
      const fixture = getFixture(fixtureName);
      const microsoftConnection = fixture.template.microsoft_connection;
      const connectionSlot = fixture.template.connection_slot;

      expect(microsoftConnection.display_name).toBe("Microsoft Connection");
      expect(connectionSlot.display_name).toBe("Connection Slot");
      expect(microsoftConnection.input_types).toEqual(["Data", "JSON"]);
      expect(connectionSlot.advanced).toBe(true);

      expect(isCanvasVisible(microsoftConnection, false)).toBe(true);
      expect(computeDisplayHandle(microsoftConnection, false)).toBe(true);
      expect(isCanvasVisible(connectionSlot, false)).toBe(false);

      const visibleFields = fixture.field_order.filter((fieldName) =>
        isCanvasVisible(fixture.template[fieldName], false),
      );
      const primaryInput = findPrimaryInput(
        visibleFields,
        fixture.template,
        false,
        `${fixtureName}-test-node`,
        [],
      );

      expect(visibleFields).toContain("microsoft_connection");
      expect(visibleFields).not.toContain("connection_slot");
      expect(primaryInput.primaryInputFieldName).toBe("microsoft_connection");
    },
  );

  it.each(fixtureNames)(
    "%s renders Microsoft Connection without making Connection Slot a primary canvas field",
    (fixtureName) => {
      renderFixture(fixtureName);

      const microsoftConnection = screen.getByTestId(
        "node-input-microsoft_connection",
      );

      expect(microsoftConnection).toHaveTextContent("Microsoft Connection");
      expect(microsoftConnection).toHaveAttribute(
        "data-display-handle",
        "true",
      );
      expect(microsoftConnection).toHaveAttribute("data-primary", "true");
      expect(
        screen.queryByTestId("node-input-connection_slot"),
      ).not.toBeInTheDocument();
      expect(screen.queryByText("Connection Slot")).not.toBeInTheDocument();
    },
  );
});
