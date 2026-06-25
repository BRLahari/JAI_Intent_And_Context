const mockApiPost = jest.fn();
const mockQueryClient = {
  invalidateQueries: jest.fn(),
};

jest.mock("@/controllers/API/api", () => ({
  api: { post: mockApiPost },
}));

jest.mock("@/controllers/API/services/request-processor", () => ({
  UseRequestProcessor: jest.fn(() => ({
    // biome-ignore lint/suspicious/noExplicitAny: test mock captures the hook mutation function
    mutate: jest.fn((_key: any, fn: any, options: any) => ({
      // biome-ignore lint/suspicious/noExplicitAny: test payload mirrors mutation input
      mutate: async (payload: any) => {
        const result = await fn(payload);
        options?.onSettled?.(result);
        return result;
      },
    })),
    queryClient: mockQueryClient,
  })),
}));

import { usePostMicrosoftAuthorize } from "../use-post-microsoft-authorize";
import { usePostMicrosoftReconsent } from "../use-post-microsoft-reconsent";

describe("Microsoft authorization mutations", () => {
  beforeEach(() => {
    jest.clearAllMocks();
    mockApiPost.mockResolvedValue({
      data: { authorization_url: "/oauth/start" },
    });
  });

  it("posts authorize payload with return_url and fallback flow id", async () => {
    const mutation = usePostMicrosoftAuthorize({
      connectionSlot: "default",
      flowId: "params-flow",
    });

    await mutation.mutate({
      return_url: "/flow/params-flow?tab=canvas",
      requested_scopes: ["Mail.Read"],
      requested_applications: ["outlook_mail"],
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/microsoft/connection-slots/default/authorize",
      {
        flow_id: "params-flow",
        return_url: "/flow/params-flow?tab=canvas",
        requested_scopes: ["Mail.Read"],
        requested_applications: ["outlook_mail"],
      },
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("return_path");
  });

  it("posts reconsent payload with return_url and payload flow id", async () => {
    const mutation = usePostMicrosoftReconsent({
      connectionSlot: "default",
      flowId: "params-flow",
    });

    await mutation.mutate({
      flow_id: "payload-flow",
      return_url: "/flow/payload-flow#canvas",
      requested_scopes: ["Files.ReadWrite.All"],
      requested_applications: ["powerpoint"],
    });

    expect(mockApiPost).toHaveBeenCalledWith(
      "/api/v1/microsoft/connection-slots/default/reconsent",
      {
        flow_id: "payload-flow",
        return_url: "/flow/payload-flow#canvas",
        missing_scopes: ["Files.ReadWrite.All"],
        applications: ["powerpoint"],
      },
    );
    expect(mockApiPost.mock.calls[0][1]).not.toHaveProperty("return_path");
  });
});
