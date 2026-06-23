import { useMemo } from "react";
import { useGetEnabledModels } from "@/controllers/API/queries/models/use-get-enabled-models";
import { useGetModelProviders } from "@/controllers/API/queries/models/use-get-model-providers";
import type {
  WorkspaceLanguageModelOption,
  WorkspaceLanguageModelSelection,
} from "./types";

type UseAvailableLanguageModelsArgs = {
  selectedModel?: WorkspaceLanguageModelSelection | null;
};

const isLanguageModelMetadata = (
  metadata: Record<string, unknown>,
): boolean => {
  const modelType = metadata.model_type;
  if (modelType === "embeddings") return false;
  if (typeof modelType === "string") {
    return modelType === "llm" || modelType === "language";
  }
  return true;
};

const isEmbeddingModelName = (name: string): boolean =>
  name.toLowerCase().includes("embedding");

export function useAvailableLanguageModels({
  selectedModel,
}: UseAvailableLanguageModelsArgs = {}) {
  const providersQuery = useGetModelProviders({});
  const enabledModelsQuery = useGetEnabledModels();

  const options = useMemo<WorkspaceLanguageModelOption[]>(() => {
    const enabledModels = enabledModelsQuery.data?.enabled_models ?? {};
    const availableOptions: WorkspaceLanguageModelOption[] = [];
    const seen = new Set<string>();

    for (const providerInfo of providersQuery.data ?? []) {
      if (!providerInfo.is_enabled && !providerInfo.is_configured) continue;
      const providerModels = enabledModels[providerInfo.provider] ?? {};

      for (const model of providerInfo.models ?? []) {
        const metadata = (model.metadata ?? {}) as Record<string, unknown>;
        if (!isLanguageModelMetadata(metadata)) continue;
        if (isEmbeddingModelName(model.model_name)) continue;
        if (providerModels[model.model_name] !== true) continue;

        const key = `${providerInfo.provider}::${model.model_name}`;
        seen.add(key);
        availableOptions.push({
          provider: providerInfo.provider,
          name: model.model_name,
          icon: providerInfo.icon,
          metadata,
          available: true,
        });
      }
    }

    if (selectedModel?.provider && selectedModel.name) {
      const selectedKey = `${selectedModel.provider}::${selectedModel.name}`;
      if (!seen.has(selectedKey)) {
        const selectedProvider = providersQuery.data?.find(
          (provider) => provider.provider === selectedModel.provider,
        );
        const selectedRegistryModel = selectedProvider?.models?.find(
          (model) => model.model_name === selectedModel.name,
        );
        const metadata = (selectedRegistryModel?.metadata ?? {}) as Record<
          string,
          unknown
        >;
        let unavailableReason: WorkspaceLanguageModelOption["unavailableReason"] =
          "not_enabled";

        if (providersQuery.error || enabledModelsQuery.error) {
          unavailableReason = "load_failed";
        } else if (!selectedProvider) {
          unavailableReason = "missing_credentials";
        } else if (
          !selectedProvider.is_enabled &&
          !selectedProvider.is_configured
        ) {
          unavailableReason = "disabled";
        } else if (!isLanguageModelMetadata(metadata)) {
          unavailableReason = "wrong_type";
        }

        availableOptions.unshift({
          provider: selectedModel.provider,
          name: selectedModel.name,
          icon: selectedProvider?.icon,
          metadata,
          available: false,
          unavailableReason,
        });
      }
    }

    return availableOptions;
  }, [
    enabledModelsQuery.data,
    enabledModelsQuery.error,
    providersQuery.data,
    providersQuery.error,
    selectedModel,
  ]);

  const groupedOptions = useMemo(() => {
    return options.reduce<Record<string, WorkspaceLanguageModelOption[]>>(
      (groups, option) => {
        groups[option.provider] = groups[option.provider] ?? [];
        groups[option.provider].push(option);
        return groups;
      },
      {},
    );
  }, [options]);

  const retry = () => {
    void providersQuery.refetch?.();
    void enabledModelsQuery.refetch?.();
  };

  return {
    options,
    groupedOptions,
    isLoading: providersQuery.isLoading || enabledModelsQuery.isLoading,
    isFetching: providersQuery.isFetching || enabledModelsQuery.isFetching,
    isError: Boolean(providersQuery.error || enabledModelsQuery.error),
    retry,
  };
}
