import ShadTooltip from "@/components/common/shadTooltipComponent";
import {
  CHAT_UPLOAD_ATTACHMENT_ACCEPT,
  CHAT_UPLOAD_ATTACHMENT_TOOLTIP,
} from "@/constants/file-upload-constants";
import ForwardedIconComponent from "../../../../../../components/common/genericIconComponent";
import { Button } from "../../../../../../components/ui/button";

interface UploadFileButtonProps {
  fileInputRef: React.RefObject<HTMLInputElement | null>;
  handleFileChange: (event: React.ChangeEvent<HTMLInputElement>) => void;
  handleButtonClick: () => void;
  isBuilding: boolean;
  disabled?: boolean;
  disabledReason?: string;
}

const UploadFileButton = ({
  fileInputRef,
  handleFileChange,
  handleButtonClick,
  isBuilding,
  disabled = false,
  disabledReason,
}: UploadFileButtonProps) => {
  const isDisabled = disabled || isBuilding;
  const handleClick = (e: React.MouseEvent<HTMLButtonElement>) => {
    e.stopPropagation();
    if (isDisabled) {
      e.preventDefault();
      return;
    }
    handleButtonClick();
  };

  return (
    <ShadTooltip
      styleClasses="z-50"
      side="right"
      content={disabledReason ?? CHAT_UPLOAD_ATTACHMENT_TOOLTIP}
    >
      <div>
        <input
          disabled={isDisabled}
          type="file"
          ref={fileInputRef}
          style={{ display: "none" }}
          onChange={handleFileChange}
          accept={CHAT_UPLOAD_ATTACHMENT_ACCEPT}
        />
        <Button
          disabled={isDisabled}
          className={`btn-playground-actions ${
            isDisabled
              ? "cursor-not-allowed text-muted-foreground opacity-50"
              : "text-muted-foreground hover:text-primary"
          }`}
          onClick={handleClick}
          data-testid="upload-file-button"
          aria-disabled={isDisabled}
          title={disabledReason}
          aria-label={disabledReason ?? CHAT_UPLOAD_ATTACHMENT_TOOLTIP}
          unstyled
        >
          <ForwardedIconComponent className="h-[18px] w-[18px]" name="File" />
        </Button>
      </div>
    </ShadTooltip>
  );
};

export default UploadFileButton;
