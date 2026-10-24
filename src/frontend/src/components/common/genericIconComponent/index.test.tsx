import { render, screen } from "@testing-library/react";
import { createElement } from "react";

jest.unmock("@/components/common/genericIconComponent");
jest.mock("../../../stores/darkStore", () => ({
  useDarkStore: () => ({ dark: true }),
}));
jest.mock("../../../utils/styleUtils", () => {
  const getIcon = (name) =>
    name === "Custom"
      ? ({ isDark, ...props }) =>
          createElement("svg", { ...props, "data-theme": String(isDark) })
      : (props) => createElement("svg", props);
  return {
    getCachedIcon: getIcon,
    getNodeIcon: (name) => Promise.resolve(getIcon(name)),
    iconSupportsTheme: (name) => name === "Custom",
  };
});

import Icon from ".";

it("keeps the isDark prop off third-party SVG elements", async () => {
  render(<Icon name="Copy" />);
  expect(await screen.findByTestId("icon-Copy")).not.toHaveAttribute("isDark");
});

it("still supplies the theme to custom icons", async () => {
  render(<Icon name="Custom" />);
  expect(await screen.findByTestId("icon-Custom")).toHaveAttribute(
    "data-theme",
    "true",
  );
});
