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
});
