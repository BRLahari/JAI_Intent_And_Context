import {
  normalizeConversationFile,
  normalizeConversationFiles,
} from "./normalizeConversationFiles";

describe("normalizeConversationFiles", () => {
  it("maps string file paths to conversation files with basename names", () => {
    expect(normalizeConversationFile("/tmp/uploads/report.pdf")).toEqual({
      filePath: "/tmp/uploads/report.pdf",
      name: "report.pdf",
    });
  });

  it("maps object files from path, filePath, or uri fields", () => {
    expect(
      normalizeConversationFiles([
        { path: "/tmp/a.txt", filename: "A.txt", attachmentId: "att-1" },
        { filePath: "s3://bucket/b.png", name: "b.png", mimeType: "image/png" },
        { uri: "file:///tmp/c.csv", sizeBytes: 42 },
      ]),
    ).toEqual([
      {
        attachmentId: "att-1",
        filePath: "/tmp/a.txt",
        name: "A.txt",
      },
      {
        filePath: "s3://bucket/b.png",
        name: "b.png",
        mimeType: "image/png",
      },
      {
        filePath: "file:///tmp/c.csv",
        name: "c.csv",
        sizeBytes: 42,
      },
    ]);
  });

  it("does not turn attachment metadata alone into runtime file paths", () => {
    expect(
      normalizeConversationFiles([
        { attachmentId: "att-only", name: "receipt.pdf" },
        { id: "legacy-attachment-id", filename: "image.png" },
      ]),
    ).toEqual([]);
  });
  it("normalizes legacy string/path/uri values to display names and runtime file paths only", () => {
    expect(
      normalizeConversationFiles([
        "file:///tmp/no-run/report final.csv",
        {
          uri: "s3://workspace/uploads/original-name.pdf",
          filename: "original-name.pdf",
          id: "attachment-row-id",
        },
      ]),
    ).toEqual([
      {
        filePath: "file:///tmp/no-run/report final.csv",
        name: "report final.csv",
      },
      {
        attachmentId: "attachment-row-id",
        filePath: "s3://workspace/uploads/original-name.pdf",
        name: "original-name.pdf",
      },
    ]);
  });

  it("does not promote attachment-id-only metadata into runtime files[]", () => {
    const normalized = normalizeConversationFiles([
      { attachmentId: "attachment-row-id", name: "display-only.pdf" },
    ]);

    expect(normalized).toEqual([]);
    expect(normalized).not.toContainEqual(
      expect.objectContaining({ filePath: "attachment-row-id" }),
    );
  });
});

it("uses the basename for persisted string file paths", () => {
  expect(normalizeConversationFiles(["flow/path/my-file.txt"])).toEqual([
    { filePath: "flow/path/my-file.txt", name: "my-file.txt" },
  ]);
});
