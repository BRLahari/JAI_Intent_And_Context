import { render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import DictComponent from "../index";

const mockDictAreaModal = jest.fn(
  ({
    children,
    onChange,
    value,
  }: {
    children: ReactNode;
    onChange: (obj: object) => void;
    value: object;
  }) => (
    <div data-testid="dict-area-modal" data-value={JSON.stringify(value)}>
      <button type="button" onClick={() => onChange({ key: "value" })}>
        trigger change
      </button>
      {children}
    </div>
  ),
);

jest.mock("@/modals/dictAreaModal", () => ({
  __esModule: true,
  default: (props: {
    children: ReactNode;
    onChange: (obj: object) => void;
    value: object;
  }) => mockDictAreaModal(props),
}));

jest.mock("@/constants/constants", () => ({ ICON_STROKE_WIDTH: 1.5 }));

jest.mock("@/utils/utils", () => ({
  classNames: (...args: string[]) => args.filter(Boolean).join(" "),
  cn: (...args: string[]) => args.filter(Boolean).join(" "),
  toTitleCase: (value: string) => value,
}));

jest.mock("@/components/common/genericIconComponent", () => ({
  __esModule: true,
  default: () => <span data-testid="dict-icon" />,
}));

const renderDictComponent = (
  value: object | object[] | string | null | undefined,
) => {
  const handleOnNewValue = jest.fn();

  render(
    <DictComponent
      value={value as object | object[] | string}
      handleOnNewValue={handleOnNewValue}
      disabled={false}
      editNode={false}
      id="dict-input"
      name="dict"
    />,
  );

  return { handleOnNewValue };
};

describe("DictComponent", () => {
  beforeEach(() => {
    jest.clearAllMocks();
  });

  it("renders without throwing when value is undefined", () => {
    expect(() => renderDictComponent(undefined)).not.toThrow();
    expect(screen.getByTestId("dict-area-modal")).toHaveAttribute(
      "data-value",
      "{}",
    );
  });

  it("renders null as an empty object", () => {
    renderDictComponent(null);

    expect(screen.getByTestId("dict-area-modal")).toHaveAttribute(
      "data-value",
      "{}",
    );
  });

  it('renders string "{}" as an empty object', () => {
    renderDictComponent("{}");

    expect(screen.getByTestId("dict-area-modal")).toHaveAttribute(
      "data-value",
      "{}",
    );
  });

  it("calls handleOnNewValue with the object received from the modal", () => {
    const { handleOnNewValue } = renderDictComponent({});

    screen.getByText("trigger change").click();

    expect(handleOnNewValue).toHaveBeenCalledWith({ value: { key: "value" } });
  });
});
