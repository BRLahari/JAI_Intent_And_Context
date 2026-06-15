import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";
import UploadFileButton from "../upload-file-button";

jest.mock("@/components/common/shadTooltipComponent", () => ({
  __esModule: true,
  default: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

jest.mock("@/components/common/genericIconComponent", () => ({
  __esModule: true,
  default: () => <span data-testid="file-icon" />,
}));

describe("UploadFileButton", () => {
  it("shows a disabled workflow state and does not open the file input", () => {
    const handleButtonClick = jest.fn();

    render(
      <UploadFileButton
        isBuilding={false}
        fileInputRef={React.createRef<HTMLInputElement>()}
        handleFileChange={() => {}}
        handleButtonClick={handleButtonClick}
        disabled={true}
        disabledReason="This workflow does not accept file uploads."
      />,
    );

    const button = screen.getByTestId("upload-file-button");

    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(button).toHaveAttribute(
      "aria-label",
      "This workflow does not accept file uploads.",
    );

    fireEvent.click(button);

    expect(handleButtonClick).not.toHaveBeenCalled();
  });

  it("opens the file input when enabled", () => {
    const handleButtonClick = jest.fn();

    render(
      <UploadFileButton
        isBuilding={false}
        fileInputRef={React.createRef<HTMLInputElement>()}
        handleFileChange={() => {}}
        handleButtonClick={handleButtonClick}
      />,
    );

    fireEvent.click(screen.getByTestId("upload-file-button"));

    expect(handleButtonClick).toHaveBeenCalledTimes(1);
  });
});
