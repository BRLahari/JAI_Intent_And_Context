import { ENABLE_FILES_ON_PLAYGROUND } from "@/customization/feature-flags";

const useDragAndDrop = (
  setIsDragging: (value: boolean) => void,
  playgroundPage: boolean,
  uploadEnabled = true,
) => {
  const dragOver = (e) => {
    if (playgroundPage && (!ENABLE_FILES_ON_PLAYGROUND || !uploadEnabled))
      return;
    e.preventDefault();
    if (e.dataTransfer.types.some((type) => type === "Files")) {
      setIsDragging(true);
    }
  };

  const dragEnter = (e) => {
    if (playgroundPage && (!ENABLE_FILES_ON_PLAYGROUND || !uploadEnabled))
      return;
    if (e.dataTransfer.types.some((type) => type === "Files")) {
      setIsDragging(true);
    }
    e.preventDefault();
  };

  const dragLeave = (e) => {
    if (playgroundPage && (!ENABLE_FILES_ON_PLAYGROUND || !uploadEnabled))
      return;
    e.preventDefault();
    setIsDragging(false);
  };

  return {
    dragOver,
    dragEnter,
    dragLeave,
  };
};

export default useDragAndDrop;
