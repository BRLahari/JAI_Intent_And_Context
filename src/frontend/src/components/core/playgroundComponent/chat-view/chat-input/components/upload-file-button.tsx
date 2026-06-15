import { useTranslation } from "react-i18next";
import ForwardedIconComponent from "@/components/common/genericIconComponent";
import ShadTooltip from "@/components/common/shadTooltipComponent";
import { Button } from "@/components/ui/button";
import { CHAT_UPLOAD_ATTACHMENT_ACCEPT } from "@/constants/file-upload-constants";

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
  const { t } = useTranslation();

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
      content={disabledReason ?? t("chat.attachFileTooltip")}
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
          className={`h-7 w-7 px-0 flex items-center justify-center ${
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
