import { spawnSync } from "node:child_process";
import path from "node:path";

describe("conversation feature architecture", () => {
  it("does not import AgentWorkspacePage internals", () => {
    const frontendRoot = path.resolve(__dirname, "../../../..");
    const result = spawnSync(
      "rg",
      [
        "@/pages/AgentWorkspacePage",
        "src/features/conversation",
        "--glob",
        "!**/*.test.ts",
      ],
      { cwd: frontendRoot, encoding: "utf8" },
    );

    expect(result.status).toBe(1);
    expect(result.stdout.trim()).toBe("");
  });
});
