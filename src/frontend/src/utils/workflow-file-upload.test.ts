import type { AllNodeType } from "@/types/flow";
import { workflowSupportsFileUpload } from "./workflow-file-upload";

const fileNode = {
  id: "file-1",
  type: "genericNode",
  data: { type: "File", node: { template: { file_path: { type: "file" } } } },
};

const chatInputNode = {
  id: "chat-input-1",
  type: "genericNode",
  data: {
    type: "ChatInput",
    node: { template: { input_value: { value: "", type: "str" } } },
  },
};

describe("workflowSupportsFileUpload", () => {
  it("does not enable Playground uploads from non-input file-capable nodes", () => {
    expect(
      workflowSupportsFileUpload(
        [chatInputNode, fileNode] as unknown as AllNodeType[],
        [{ id: "chat-input-1", type: "ChatInput" }],
      ),
    ).toBe(false);
  });

  it("enables Playground uploads when an input node accepts files", () => {
    expect(
      workflowSupportsFileUpload(
        [
          {
            ...chatInputNode,
            data: {
              ...chatInputNode.data,
              node: { template: { files: { type: "file" } } },
            },
          },
        ] as unknown as AllNodeType[],
        [{ id: "chat-input-1", type: "ChatInput" }],
      ),
    ).toBe(true);
  });

  it("does not infer upload support when no workflow inputs are registered", () => {
    expect(
      workflowSupportsFileUpload([fileNode] as unknown as AllNodeType[], []),
    ).toBe(false);
  });
});
