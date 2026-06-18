import type { AllNodeType } from "@/types/flow";

const FILE_FIELD_NAMES = new Set([
  "file",
  "files",
  "file_path",
  "file_paths",
  "upload",
  "attachments",
  "input_file",
]);

const FILE_FIELD_NAMES_NORMALIZED = new Set(
  Array.from(FILE_FIELD_NAMES).map((name) => name.replace(/[\s_-]/g, "")),
);

const FILE_INPUT_TYPES = new Set([
  "file",
  "files",
  "fileinput",
  "fileinput[]",
  "filepath",
  "filepath[]",
  "attachment",
  "attachments",
]);

type WorkflowInput = {
  type?: string;
  id?: string;
  displayName?: string;
  [key: string]: unknown;
};

const normalize = (value: unknown): string =>
  typeof value === "string" ? value.toLowerCase().replace(/[\s_-]/g, "") : "";

const normalizeFieldName = (value: unknown): string =>
  typeof value === "string" ? value.toLowerCase() : "";

const valueLooksFileCapable = (value: unknown): boolean => {
  if (typeof value !== "string") {
    return false;
  }

  const normalizedValue = normalize(value);
  return FILE_INPUT_TYPES.has(normalizedValue);
};

const arrayHasFileType = (value: unknown): boolean =>
  Array.isArray(value) && value.some((item) => valueLooksFileCapable(item));

const fieldSupportsFileUpload = (
  fieldName: string,
  field: unknown,
): boolean => {
  const normalizedFieldName = normalizeFieldName(fieldName);
  if (
    FILE_FIELD_NAMES.has(normalizedFieldName) ||
    FILE_FIELD_NAMES_NORMALIZED.has(normalize(fieldName))
  ) {
    return true;
  }

  if (!field || typeof field !== "object") {
    return false;
  }

  const fieldConfig = field as Record<string, unknown>;
  const fieldNameCandidates = [
    fieldConfig.name,
    fieldConfig.display_name,
    fieldConfig.field_name,
    fieldConfig.key,
  ];

  if (
    fieldNameCandidates.some(
      (candidate) =>
        FILE_FIELD_NAMES.has(normalizeFieldName(candidate)) ||
        FILE_FIELD_NAMES_NORMALIZED.has(normalize(candidate)),
    )
  ) {
    return true;
  }

  return (
    valueLooksFileCapable(fieldConfig.type) ||
    valueLooksFileCapable(fieldConfig.input_type) ||
    valueLooksFileCapable(fieldConfig._input_type) ||
    arrayHasFileType(fieldConfig.input_types) ||
    arrayHasFileType(fieldConfig.types) ||
    fieldConfig.temp_file === true
  );
};

export const nodeSupportsFileUpload = (node: AllNodeType): boolean => {
  if (node.type === "noteNode") {
    return false;
  }

  const nodeData = node.data;
  const nodeType = nodeData?.type;
  const nodeTemplate = nodeData?.node?.template;

  if (valueLooksFileCapable(nodeType)) {
    return true;
  }

  if (!nodeTemplate || typeof nodeTemplate !== "object") {
    return false;
  }

  return Object.entries(nodeTemplate).some(([fieldName, field]) =>
    fieldSupportsFileUpload(fieldName, field),
  );
};

export const workflowSupportsFileUpload = (
  nodes: AllNodeType[],
  inputs: WorkflowInput[],
): boolean => {
  if (inputs.length === 0) {
    return false;
  }

  const inputIds = new Set(inputs.map((input) => input.id).filter(Boolean));

  return nodes.some((node) => {
    if (!inputIds.has(node.id)) {
      return false;
    }

    return nodeSupportsFileUpload(node);
  });
};
