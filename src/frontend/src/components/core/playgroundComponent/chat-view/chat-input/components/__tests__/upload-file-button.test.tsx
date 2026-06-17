import { fireEvent, render, screen } from "@testing-library/react";
import React from "react";
import { CHAT_UPLOAD_ATTACHMENT_ACCEPT } from "@/constants/file-upload-constants";
import UploadFileButton from "../upload-file-button";

jest.mock("@/components/common/shadTooltipComponent", () => ({
  __esModule: true,
  default: ({
    children,
    content,
  }: {
    children: React.ReactNode;
    content: string;
  }) => (
    <div data-testid="tooltip" data-content={content}>
      {children}
    </div>
  ),
}));

jest.mock("@/components/common/genericIconComponent", () => ({
  __esModule: true,
  default: () => <span data-testid="file-icon" />,
}));

const DEFAULT_TOOLTIP =
  "Attach file (images, pdf, csv, docx, txt, md, json, yaml, xml, html, code files)";

const renderUploadFileButton = (
  props: Partial<React.ComponentProps<typeof UploadFileButton>> = {},
) => {
  const defaultProps: React.ComponentProps<typeof UploadFileButton> = {
    isBuilding: false,
    fileInputRef: React.createRef<HTMLInputElement>(),
    handleFileChange: jest.fn(),
    handleButtonClick: jest.fn(),
  };

  return render(<UploadFileButton {...defaultProps} {...props} />);
};

describe("UploadFileButton", () => {
  it("renders without throwing a ReferenceError", () => {
    expect(() => renderUploadFileButton()).not.toThrow();
    expect(screen.getByTestId("upload-file-button")).toBeInTheDocument();
  });

  it("uses the translated default tooltip for tooltip content, title, and aria-label", () => {
    renderUploadFileButton();

    const button = screen.getByTestId("upload-file-button");
    expect(screen.getByTestId("tooltip")).toHaveAttribute(
      "data-content",
      DEFAULT_TOOLTIP,
    );
    expect(button).toHaveAttribute("title", DEFAULT_TOOLTIP);
    expect(button).toHaveAttribute("aria-label", DEFAULT_TOOLTIP);
  });

  it("uses disabledReason for tooltip content, title, and aria-label", () => {
    const disabledReason = "This workflow does not accept file uploads.";
    renderUploadFileButton({ disabled: true, disabledReason });

    const button = screen.getByTestId("upload-file-button");
    expect(screen.getByTestId("tooltip")).toHaveAttribute(
      "data-content",
      disabledReason,
    );
    expect(button).toHaveAttribute("title", disabledReason);
    expect(button).toHaveAttribute("aria-label", disabledReason);
  });

  it("sets the file input accept attribute to the attachment accept list", () => {
    const { container } = renderUploadFileButton();

    const input = container.querySelector('input[type="file"]');
    expect(input).toHaveAttribute("accept", CHAT_UPLOAD_ATTACHMENT_ACCEPT);
  });

  it("calls handleButtonClick when enabled and not building", () => {
    const handleButtonClick = jest.fn();
    renderUploadFileButton({
      disabled: false,
      isBuilding: false,
      handleButtonClick,
    });

    fireEvent.click(screen.getByTestId("upload-file-button"));

    expect(handleButtonClick).toHaveBeenCalledTimes(1);
  });

  it("does not call handleButtonClick when disabled", () => {
    const handleButtonClick = jest.fn();
    renderUploadFileButton({ disabled: true, handleButtonClick });

    fireEvent.click(screen.getByTestId("upload-file-button"));

    expect(handleButtonClick).not.toHaveBeenCalled();
  });

  it("does not call handleButtonClick when building", () => {
    const handleButtonClick = jest.fn();
    renderUploadFileButton({ isBuilding: true, handleButtonClick });

    fireEvent.click(screen.getByTestId("upload-file-button"));

    expect(handleButtonClick).not.toHaveBeenCalled();
  });
});
