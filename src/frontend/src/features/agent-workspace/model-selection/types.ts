export type WorkspaceLanguageModelUnavailableReason =
  | "missing_credentials"
  | "disabled"
  | "not_enabled"
  | "wrong_type"
  | "load_failed"
  | "unknown";

export type WorkspaceLanguageModelOption = {
  provider: string;
  name: string;
  icon?: string;
  metadata?: Record<string, unknown>;
  available: boolean;
  unavailableReason?: WorkspaceLanguageModelUnavailableReason;
};

export type WorkspaceLanguageModelSelection = {
  provider: string;
  name: string;
};
