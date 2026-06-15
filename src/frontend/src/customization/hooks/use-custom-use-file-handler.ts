import { useFileHandler } from "@/modals/IOModal/components/chatView/chatInput/hooks/use-file-handler";

export const customUseFileHandler = (
  currentFlowId: string,
  playgroundPage = false,
  uploadEnabled = true,
  disabledReason?: string,
) => {
  return useFileHandler(
    currentFlowId,
    playgroundPage,
    uploadEnabled,
    disabledReason,
  );
};

export default customUseFileHandler;
