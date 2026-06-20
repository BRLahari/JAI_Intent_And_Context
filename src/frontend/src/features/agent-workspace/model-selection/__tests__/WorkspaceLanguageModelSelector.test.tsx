import { fireEvent, render, screen } from "@testing-library/react";
import { renderHook } from "@testing-library/react";
import type { EnabledModelsResponse } from "@/controllers/API/queries/models/use-get-enabled-models";
import type { ModelProviderWithStatus } from "@/controllers/API/queries/models/use-get-model-providers";
import { WorkspaceLanguageModelSelector } from "../WorkspaceLanguageModelSelector";
import { useAvailableLanguageModels } from "../useAvailableLanguageModels";

const refetchProviders = jest.fn();
const refetchEnabledModels = jest.fn();
type MockQueryResult<T> = {
  data?: T;
  error: Error | null;
  isLoading: boolean;
  isFetching: boolean;
  refetch: jest.Mock;
};

let providersResult: MockQueryResult<ModelProviderWithStatus[]>;
let enabledModelsResult: MockQueryResult<EnabledModelsResponse>;

jest.mock("@/controllers/API/queries/models/use-get-model-providers", () => ({
  useGetModelProviders: jest.fn(() => providersResult),
}));

jest.mock("@/controllers/API/queries/models/use-get-enabled-models", () => ({
  useGetEnabledModels: jest.fn(() => enabledModelsResult),
}));

const baseProviders = [
  {
    provider: "OpenAI",
    icon: "OpenAI",
    is_enabled: true,
    is_configured: true,
    models: [
      {
        model_name: "gpt-4o",
        metadata: { model_type: "llm", tool_calling: false },
      },
      {
        model_name: "gpt-4o-tools",
        metadata: { model_type: "llm", tool_calling: true },
      },
      {
        model_name: "text-embedding-3-small",
        metadata: { model_type: "embeddings" },
      },
      {
        model_name: "disabled-model",
        metadata: { model_type: "llm" },
      },
    ],
  },
  {
    provider: "Anthropic",
    icon: "Anthropic",
    is_enabled: false,
    is_configured: false,
    models: [
      {
        model_name: "claude-3",
        metadata: { model_type: "llm" },
      },
    ],
  },
];

const resetQueries = () => {
  refetchProviders.mockClear();
  refetchEnabledModels.mockClear();
  providersResult = {
    data: baseProviders,
    error: null,
    isLoading: false,
    isFetching: false,
    refetch: refetchProviders,
  };
  enabledModelsResult = {
    data: {
      enabled_models: {
        OpenAI: {
          "gpt-4o": true,
          "gpt-4o-tools": true,
          "text-embedding-3-small": true,
          "disabled-model": false,
        },
      },
    },
    error: null,
    isLoading: false,
    isFetching: false,
    refetch: refetchEnabledModels,
  };
};

describe("WorkspaceLanguageModelSelector", () => {
  beforeEach(resetQueries);

  it("filters out disabled models", () => {
    const { result } = renderHook(() => useAvailableLanguageModels());

    expect(result.current.options.map((option) => option.name)).not.toContain(
      "disabled-model",
    );
  });

  it("filters out embedding models", () => {
    const { result } = renderHook(() => useAvailableLanguageModels());

    expect(result.current.options.map((option) => option.name)).not.toContain(
      "text-embedding-3-small",
    );
  });

  it("does not require tool_calling=True", () => {
    const { result } = renderHook(() => useAvailableLanguageModels());

    expect(result.current.options).toEqual(
      expect.arrayContaining([
        expect.objectContaining({ name: "gpt-4o", available: true }),
        expect.objectContaining({ name: "gpt-4o-tools", available: true }),
      ]),
    );
  });

  it("preserves unavailable saved selection with warning", () => {
    render(
      <WorkspaceLanguageModelSelector
        value={{ provider: "Anthropic", name: "claude-3" }}
        onChange={jest.fn()}
      />,
    );

    expect(screen.getByTestId("workspace-language-model-selector")).toHaveValue(
      "Anthropic::claude-3",
    );
    expect(
      screen.getByTestId("workspace-language-model-warning"),
    ).toHaveTextContent("unavailable");
  });

  it("retry callback works when providers/enabled models failed", () => {
    providersResult = {
      ...providersResult,
      data: [],
      error: new Error("providers failed"),
    };
    enabledModelsResult = {
      ...enabledModelsResult,
      data: undefined,
      error: new Error("enabled failed"),
    };

    render(<WorkspaceLanguageModelSelector onChange={jest.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /retry/i }));

    expect(refetchProviders).toHaveBeenCalledTimes(1);
    expect(refetchEnabledModels).toHaveBeenCalledTimes(1);
  });

  it("keeps retry visible when failed loads preserve a saved selection", () => {
    providersResult = {
      ...providersResult,
      data: [],
      error: new Error("providers failed"),
    };
    enabledModelsResult = {
      ...enabledModelsResult,
      data: undefined,
      error: new Error("enabled failed"),
    };

    render(
      <WorkspaceLanguageModelSelector
        value={{ provider: "OpenAI", name: "gpt-4o" }}
        onChange={jest.fn()}
      />,
    );

    expect(
      screen.getByTestId("workspace-language-model-error"),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it("emits provider and name on selection", () => {
    const onChange = jest.fn();
    render(<WorkspaceLanguageModelSelector onChange={onChange} />);

    fireEvent.change(screen.getByTestId("workspace-language-model-selector"), {
      target: { value: "OpenAI::gpt-4o" },
    });

    expect(onChange).toHaveBeenCalledWith({
      provider: "OpenAI",
      name: "gpt-4o",
    });
  });
});
