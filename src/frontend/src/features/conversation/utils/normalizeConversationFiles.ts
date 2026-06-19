import type { ConversationFile } from "../contracts/conversationTypes";

type LegacyFileRecord = Record<string, unknown>;

const basename = (filePath: string) => {
  const normalizedPath = filePath.replace(/\\/g, "/");
  const segments = normalizedPath.split("/").filter(Boolean);

  return segments.at(-1) ?? filePath;
};

const readString = (record: LegacyFileRecord, keys: string[]) => {
  for (const key of keys) {
    const value = record[key];

    if (typeof value === "string" && value.trim()) {
      return value;
    }
  }

  return undefined;
};

const readNumber = (record: LegacyFileRecord, keys: string[]) => {
  for (const key of keys) {
    const value = record[key];

    if (typeof value === "number" && Number.isFinite(value)) {
      return value;
    }
  }

  return undefined;
};

export function normalizeConversationFile(
  file: unknown,
): ConversationFile | undefined {
  if (typeof file === "string") {
    const filePath = file.trim();

    if (!filePath) {
      return undefined;
    }

    return { filePath, name: basename(filePath) };
  }

  if (!file || typeof file !== "object" || Array.isArray(file)) {
    return undefined;
  }

  const record = file as LegacyFileRecord;
  const filePath = readString(record, ["filePath", "path", "uri"]);

  // attachmentId is display/audit metadata only; it is not a runnable file path.
  if (!filePath) {
    return undefined;
  }

  const name = readString(record, ["name", "filename", "fileName"]);
  const attachmentId = readString(record, [
    "attachmentId",
    "attachment_id",
    "id",
  ]);
  const mimeType = readString(record, [
    "mimeType",
    "mime_type",
    "contentType",
    "content_type",
  ]) ?? readString(record, ["type"]);
  const sizeBytes = readNumber(record, ["sizeBytes", "size_bytes", "size"]);

  return {
    ...(attachmentId ? { attachmentId } : {}),
    filePath,
    name: name ?? basename(filePath),
    ...(mimeType ? { mimeType } : {}),
    ...(sizeBytes !== undefined ? { sizeBytes } : {}),
  };
}

export function normalizeConversationFiles(files: unknown): ConversationFile[] {
  if (!Array.isArray(files)) {
    return [];
  }

  return files
    .map(normalizeConversationFile)
    .filter((file): file is ConversationFile => file !== undefined);
}
