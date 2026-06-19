import type {
  ConversationFile,
  ConversationMessage,
} from "@/features/conversation/contracts/conversationTypes";

const isSameConversationPromptText = (first: string, second: string) =>
  first.trim().replace(/\s+/g, " ") === second.trim().replace(/\s+/g, " ");

const hasDisplayName = (file: ConversationFile) =>
  Boolean(file.name?.trim()) && file.name !== file.filePath;

const mergeConversationFile = (
  existing: ConversationFile,
  incoming: ConversationFile,
): ConversationFile => ({
  ...existing,
  ...incoming,
  name: hasDisplayName(existing) && !hasDisplayName(incoming)
    ? existing.name
    : incoming.name || existing.name,
  mimeType: incoming.mimeType ?? existing.mimeType,
  sizeBytes: incoming.sizeBytes ?? existing.sizeBytes,
  attachmentId: incoming.attachmentId ?? existing.attachmentId,
});

const mergeConversationFiles = (
  existingFiles: ConversationFile[],
  incomingFiles: ConversationFile[],
) => {
  if (existingFiles.length === 0) {
    return incomingFiles;
  }

  if (incomingFiles.length === 0) {
    return existingFiles;
  }

  const mergedFiles = [...existingFiles];

  for (const incomingFile of incomingFiles) {
    const existingIndex = mergedFiles.findIndex(
      (file) => file.filePath === incomingFile.filePath,
    );

    if (existingIndex >= 0) {
      mergedFiles[existingIndex] = mergeConversationFile(
        mergedFiles[existingIndex],
        incomingFile,
      );
      continue;
    }

    mergedFiles.push(incomingFile);
  }

  return mergedFiles;
};

export const mergeConversationMessage = (
  existing: ConversationMessage,
  incoming: ConversationMessage,
): ConversationMessage => ({
  ...existing,
  ...incoming,
  files:
    existing.role === "user" && incoming.role === "user"
      ? mergeConversationFiles(existing.files, incoming.files)
      : incoming.files,
});

export const upsertConversationMessage = (
  messages: ConversationMessage[] | undefined,
  message: ConversationMessage,
) => {
  if (messages !== undefined && !Array.isArray(messages)) {
    return messages;
  }

  const currentMessages = messages ?? [];
  const existingIndex = currentMessages.findIndex(
    (item) => item.id === message.id,
  );

  if (existingIndex >= 0) {
    return currentMessages.map((item, index) =>
      index === existingIndex ? mergeConversationMessage(item, message) : item,
    );
  }

  if (message.role === "user") {
    const duplicatePromptIndex = currentMessages.findIndex(
      (item) =>
        item.role === "user" &&
        item.sessionId === message.sessionId &&
        isSameConversationPromptText(item.text, message.text),
    );

    if (duplicatePromptIndex >= 0) {
      return currentMessages.map((item, index) =>
        index === duplicatePromptIndex
          ? mergeConversationMessage(item, message)
          : item,
      );
    }
  }

  return [...currentMessages, message];
};
