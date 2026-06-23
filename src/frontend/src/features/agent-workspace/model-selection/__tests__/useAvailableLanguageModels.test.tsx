import { renderHook } from "@testing-library/react";
import { useAvailableLanguageModels } from "../useAvailableLanguageModels";

const mockUseGetModelProviders = jest.fn();
const mockUseGetEnabledModels = jest.fn();

jest.mock("@/controllers/API/queries/models/use-get-model-providers", () => ({
  useGetModelProviders: (...args: unknown[]) =>
    mockUseGetModelProviders(...args),
}));

jest.mock("@/controllers/API/queries/models/use-get-enabled-models", () => ({
  useGetEnabledModels: (...args: unknown[]) => mockUseGetEnabledModels(...args),
}));

describe("useAvailableLanguageModels", () => {
  const providersRefetch = jest.fn();
  const enabledModelsRefetch = jest.fn();

  beforeEach(() => {
    jest.clearAllMocks();
    mockUseGetModelProviders.mockReturnValue({
      data: [
        {
          provider: "OpenAI",
          is_enabled: true,
          is_configured: false,
          icon: "openai",
          models: [
            { model_name: "gpt-4.1", metadata: { model_type: "llm" } },
            {
              model_name: "text-embedding-3-small",
              metadata: { model_type: "embeddings" },
            },
            { model_name: "gpt-tooling", metadata: { tool_calling: false } },
          ],
        },
      ],
      error: null,
      isLoading: false,
      isFetching: false,
      refetch: providersRefetch,
    });
    mockUseGetEnabledModels.mockReturnValue({
      data: {
        enabled_models: {
          OpenAI: {
            "gpt-4.1": true,
            "text-embedding-3-small": true,
            "gpt-tooling": true,
          },
        },
      },
      error: null,
      isLoading: false,
      isFetching: false,
      refetch: enabledModelsRefetch,
    });
  });

  it("returns enabled language models without embeddings or tool-calling requirements", () => {
    const { result } = renderHook(() => useAvailableLanguageModels());

    expect(result.current.options).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ provider: "OpenAI", name: "gpt-4.1" }),
        expect.objectContaining({ provider: "OpenAI", name: "gpt-tooling" }),
      ]),
    );
    expect(result.current.options).not.toEqual(
      expect.arrayContaining([
        expect.objectContaining({ name: "text-embedding-3-small" }),
      ]),
    );
  });

  it("includes stale selected models as unavailable and retries both queries", () => {
    const { result } = renderHook(() =>
      useAvailableLanguageModels({
        selectedModel: { provider: "OpenAI", name: "legacy-model" },
      }),
    );

    expect(result.current.options[0]).toEqual(
      expect.objectContaining({
        provider: "OpenAI",
        name: "legacy-model",
        available: false,
        unavailableReason: "not_enabled",
      }),
    );

    result.current.retry();

    expect(providersRefetch).toHaveBeenCalled();
    expect(enabledModelsRefetch).toHaveBeenCalled();
  });
});
