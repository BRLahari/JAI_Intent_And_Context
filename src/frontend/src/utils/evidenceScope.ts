const UUID_EVIDENCE_SCOPE_ID_PATTERN =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

export const isUuidEvidenceScopeId = (value?: string | null): value is string =>
  typeof value === "string" && UUID_EVIDENCE_SCOPE_ID_PATTERN.test(value);
