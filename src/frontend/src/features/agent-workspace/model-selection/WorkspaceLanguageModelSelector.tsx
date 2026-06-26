import type { ChangeEvent } from "react";
import { Button } from "@/components/ui/button";
import type {
  WorkspaceLanguageModelOption,
  WorkspaceLanguageModelSelection,
} from "./types";
import { useAvailableLanguageModels } from "./useAvailableLanguageModels";

type WorkspaceLanguageModelSelectorProps = {
  value?: WorkspaceLanguageModelSelection | null;
  onChange: (model: WorkspaceLanguageModelSelection) => void;
  disabled?: boolean;
};

const modelKey = (model: WorkspaceLanguageModelSelection) =>
  `${model.provider}::${model.name}`;

export function WorkspaceLanguageModelSelector({
  value,
  onChange,
  disabled,
}: WorkspaceLanguageModelSelectorProps) {
  const { groupedOptions, isLoading, isError, retry, options } =
    useAvailableLanguageModels({ selectedModel: value });
  const selectedOption = value
    ? options.find((option) => modelKey(option) === modelKey(value))
    : undefined;
  const hasAvailableOptions = options.some((option) => option.available);

  const handleChange = (event: ChangeEvent<HTMLSelectElement>) => {
    const selected = options.find(
      (option) => modelKey(option) === event.target.value,
    );
    if (!selected) return;
    onChange({ provider: selected.provider, name: selected.name });
  };

  if (isLoading) {
    return (
      <div data-testid="workspace-language-model-loading">Loading models…</div>
    );
  }

  if (isError && !hasAvailableOptions) {
    return (
      <div data-testid="workspace-language-model-error">
        <span>Couldn&apos;t load language models.</span>
        {selectedOption ? (
          <p className="text-xs text-muted-foreground">
            Saved selection: {selectedOption.provider} / {selectedOption.name}
          </p>
        ) : null}
        <Button type="button" variant="outline" size="sm" onClick={retry}>
          Retry
        </Button>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      <label
        className="text-xs font-medium"
        htmlFor="workspace-language-model-selector"
      >
        Rename model
      </label>
      <select
        id="workspace-language-model-selector"
        data-testid="workspace-language-model-selector"
        className="h-8 rounded-md border border-input bg-background px-2 text-sm"
        disabled={disabled || options.length === 0}
        value={value ? modelKey(value) : ""}
        onChange={handleChange}
      >
        <option value="" disabled>
          Select a language model
        </option>
        {(
          Object.entries(groupedOptions) as Array<
            [string, WorkspaceLanguageModelOption[]]
          >
        ).map(([provider, providerOptions]) => (
          <optgroup key={provider} label={provider}>
            {providerOptions.map((option) => (
              <option
                key={modelKey(option)}
                value={modelKey(option)}
                disabled={!option.available}
              >
                {option.name}
                {!option.available ? " (unavailable)" : ""}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
      {selectedOption && !selectedOption.available ? (
        <p
          className="text-xs text-warning"
          data-testid="workspace-language-model-warning"
        >
          The selected rename model is unavailable (
          {selectedOption.unavailableReason}). Choose another model or send
          without AI rename.
        </p>
      ) : null}
    </div>
  );
}
