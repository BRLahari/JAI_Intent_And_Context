import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import InputWrapper from "../input-wrapper";

jest.mock("@/customization/feature-flags", () => ({
  ENABLE_FILES_ON_PLAYGROUND: true,
}));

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

jest.mock("../audio-button", () => ({
  __esModule: true,
  default: () => <div data-testid="audio-button" />,
}));

jest.mock("../button-send-wrapper", () => ({
  __esModule: true,
  default: () => <div data-testid="send-button" />,
}));

jest.mock("../text-area-wrapper", () => ({
  __esModule: true,
  default: () => <textarea data-testid="text-area" />,
}));

const DISABLED_REASON = "This workflow does not accept file uploads.";

const renderInputWrapper = (
  props: Partial<React.ComponentProps<typeof InputWrapper>> = {},
) => {
  const inputRef = React.createRef<HTMLTextAreaElement>();
  const fileInputRef = React.createRef<HTMLInputElement>();
  const defaultProps: React.ComponentProps<typeof InputWrapper> = {
    isBuilding: false,
    checkSendingOk: () => true,
    send: jest.fn(),
    noInput: false,
    chatValue: "hello",
    inputRef,
    files: [],
    isDragging: false,
    handleDeleteFile: jest.fn(),
    fileInputRef,
    handleFileChange: jest.fn(),
    handleButtonClick: jest.fn(),
    uploadEnabled: true,
    uploadDisabledReason: DISABLED_REASON,
    audioRecordingState: "idle",
    onStartRecording: jest.fn(),
    onStopRecording: jest.fn(),
    isAudioSupported: false,
  };

  return {
    ...render(<InputWrapper {...defaultProps} {...props} />),
    props: { ...defaultProps, ...props },
  };
};

describe("Playground chat input wrapper", () => {
  it("disables upload file button when the workflow does not support file uploads", () => {
    const handleButtonClick = jest.fn();
    const { container } = renderInputWrapper({
      uploadEnabled: false,
      handleButtonClick,
    });

    const button = screen.getByTestId("upload-file-button");
    const input = container.querySelector('input[type="file"]');

    expect(button).toBeDisabled();
    expect(button).toHaveAttribute("aria-disabled", "true");
    expect(input).toBeDisabled();
  });

  it("shows the disabled reason in title, aria-label, and tooltip content", () => {
    renderInputWrapper({ uploadEnabled: false });

    const button = screen.getByTestId("upload-file-button");
    expect(button).toHaveAttribute("title", DISABLED_REASON);
    expect(button).toHaveAttribute("aria-label", DISABLED_REASON);
    expect(screen.getByTestId("tooltip")).toHaveAttribute(
      "data-content",
      DISABLED_REASON,
    );
  });

  it("does not call the upload handler or open the file dialog when disabled", () => {
    const handleButtonClick = jest.fn();
    const fileInputRef = React.createRef<HTMLInputElement>();
    renderInputWrapper({
      uploadEnabled: false,
      handleButtonClick,
      fileInputRef,
    });
    const clickSpy = jest.spyOn(HTMLInputElement.prototype, "click");

    fireEvent.click(screen.getByTestId("upload-file-button"));

    expect(handleButtonClick).not.toHaveBeenCalled();
    expect(clickSpy).not.toHaveBeenCalled();
    clickSpy.mockRestore();
  });

  it("keeps upload file button enabled for supported workflows", () => {
    const handleButtonClick = jest.fn();
    renderInputWrapper({ uploadEnabled: true, handleButtonClick });

    const button = screen.getByTestId("upload-file-button");
    expect(button).toBeEnabled();

    fireEvent.click(button);

    expect(handleButtonClick).toHaveBeenCalledTimes(1);
  });
});
