export type MicrosoftConnectionApplication =
  | string
  | { name?: string; display_name?: string; application?: string };

export type MicrosoftConnectionStatus = {
  ok?: boolean;
  service?: string;
  application?: string;
  operation?: string;
  api_family?: string;
  risk_level?: string;
  status?: string;
  connection_id?: string;
  email?: string;
  user_principal_name?: string;
  applications?: MicrosoftConnectionApplication[];
  authorized_applications?: MicrosoftConnectionApplication[];
  data?: {
    connected?: boolean;
    email?: string;
    user_principal_name?: string;
    applications?: MicrosoftConnectionApplication[];
    authorized_applications?: MicrosoftConnectionApplication[];
    microsoft_connection_slot?: string;
    connection_slot?: string;
    [key: string]: unknown;
  };
  requires_confirmation?: boolean;
  confirmation?: unknown;
  audit_id?: string;
  warnings?: string[];
  error?: { code?: string; message?: string; [key: string]: unknown } | null;
  metadata?: Record<string, unknown>;
  [key: string]: unknown;
};

export type MicrosoftAuthorizePayload = {
  flow_id?: string;
  return_url?: string;
  requested_scopes?: string[];
  requested_applications?: string[];
};

export type MicrosoftAuthorizeResponse = MicrosoftConnectionStatus & {
  authorization_url?: string;
  data?: MicrosoftConnectionStatus["data"] & { authorization_url?: string };
};
