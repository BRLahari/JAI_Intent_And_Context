import { useEffect, useMemo } from "react";

import { ICON_STROKE_WIDTH } from "@/constants/constants";
import DictAreaModal from "../../../../../modals/dictAreaModal";
import { classNames, cn, toTitleCase } from "../../../../../utils/utils";
import ForwardedIconComponent from "../../../../common/genericIconComponent";
import { Button } from "../../../../ui/button";
import type { InputProps } from "../../types";

const normalizeDictValue = (
  value: object | object[] | string | null | undefined,
) => {
  if (value == null || value === "{}") {
    return {};
  }

  if (typeof value === "string") {
    try {
      const parsedValue = JSON.parse(value);

      if (parsedValue !== null && typeof parsedValue === "object") {
        return parsedValue;
      }
    } catch {
      // Fall through to an empty object when the string is not valid JSON.
    }

    return {};
  }

  return value;
};

export default function DictComponent({
  value,
  handleOnNewValue,
  disabled,
  editNode = false,
  id = "",
  name = "",
  showParameter = true,
}: InputProps<
  object | object[] | string,
  { name: string }
>): JSX.Element | null {
  const normalizedValue = useMemo(() => normalizeDictValue(value), [value]);

  useEffect(() => {
    if (disabled || value == null || typeof value === "string") {
      handleOnNewValue({ value: normalizedValue }, { skipSnapshot: true });
    }
  }, [disabled, handleOnNewValue, normalizedValue, value]);
  const placeholderName = `Edit ${toTitleCase(name)}`;

  if (!showParameter) {
    return null;
  }

  return (
    <div
      className={classNames(
        "flex w-full flex-col gap-3",
        disabled ? "pointer-events-none" : "",
      )}
    >
      {
        <div className="flex w-full gap-3" data-testid={id}>
          <DictAreaModal
            value={normalizedValue}
            onChange={(obj) => {
              handleOnNewValue({ value: obj });
            }}
            disabled={disabled}
          >
            <Button
              variant="primary"
              size="sm"
              className={cn(
                "hover:bg-mute w-full font-medium text-primary",
                editNode ? "h-fit px-3 py-0.5" : "",
              )}
              data-testid={editNode ? `edit_${id}` : `${id}`}
            >
              <ForwardedIconComponent
                strokeWidth={ICON_STROKE_WIDTH}
                name="Code"
                className="h-4 w-4"
              />
              {placeholderName}
            </Button>
          </DictAreaModal>
        </div>
      }
    </div>
  );
}
