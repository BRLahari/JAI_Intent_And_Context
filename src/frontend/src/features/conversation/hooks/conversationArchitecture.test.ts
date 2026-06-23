import { spawnSync } from "node:child_process";
import path from "node:path";

const runRg = (args: string[]) =>
  spawnSync("rg", args, {
    cwd: path.resolve(__dirname, "../../../.."),
    encoding: "utf8",
  });

describe("conversation feature architecture", () => {
  it.each(["src/features/conversation", "src/features/agent-workspace"])(
    "does not import AgentWorkspacePage internals from %s",
    (featurePath) => {
      const result = runRg([
        "@/pages/AgentWorkspacePage",
        featurePath,
        "--glob",
        "!**/*.test.ts",
        "--glob",
        "!**/*.test.tsx",
        "--glob",
        "!**/*.md",
      ]);

      expect(result.status).toBe(1);
      expect(result.stdout.trim()).toBe("");
    },
  );

  it("keeps RunMainPanel from using run messages as the primary timeline source", () => {
    const result = runRg([
      "useGetWorkspaceRunMessages|selectedRunMessages",
      "src/pages/AgentWorkspacePage/components/RunMainPanel.tsx",
    ]);

    expect(result.status).toBe(1);
    expect(result.stdout.trim()).toBe("");
  });

  it("does not map WorkspaceRunAttachment.id or attachmentId-only metadata into runtime files", () => {
    const result = runRg([
      "filePath\\s*[:=]\\s*[^\\n]*(attachmentId|\\.id)|files:\\s*[^\\n]*(attachmentId|WorkspaceRunAttachment\\.id)",
      "src/features",
      "--glob",
      "!**/*.test.ts",
      "--glob",
      "!**/*.test.tsx",
      "--glob",
      "!**/*.md",
    ]);

    expect(result.status).toBe(1);
    expect(result.stdout.trim()).toBe("");
  });
});
