import type { ConversationFile } from "../contracts/conversationTypes";

export type ConversationFileListProps = {
  files: ConversationFile[];
  messageId: string;
  className?: string;
};

export function ConversationFileList({
  files,
  messageId,
  className,
}: ConversationFileListProps) {
  if (!files.length) {
    return null;
  }

  return (
    <div className={className ?? "mt-2 flex flex-wrap gap-2"}>
      {files.map((file, index) => (
        <span
          className="rounded-full border border-border bg-muted/40 px-2 py-1 text-xs text-muted-foreground"
          data-testid="conversation-file"
          key={`${messageId}-${file.filePath}-${index}`}
          title={file.filePath}
        >
          {file.name}
        </span>
      ))}
    </div>
  );
}
