import type {
  MicrosoftAuthorizeResponse,
  MicrosoftConnectionApplication,
  MicrosoftConnectionStatus,
} from "@/controllers/API/queries/microsoft";

const FORBIDDEN_SECRET_KEYS = new Set([
  "access_token",
  "refresh_token",
  "encrypted_refresh_token",
  "client_secret",
  "connector_api_key",
  "code",
  "authorization_code",
  "bearer",
]);

const APPLICATION_LABELS: Record<string, string> = {
  outlook: "Outlook",
  outlook_mail: "Outlook",
  mail: "Outlook",
  calendar: "Calendar",
  onedrive: "OneDrive",
  drive: "OneDrive",
  powerpoint: "PowerPoint",
  powerbi: "Power BI",
  power_bi: "Power BI",
  fabric: "Fabric",
  dataverse: "Dataverse",
  dynamics: "Dynamics",
};

export const getMicrosoftApplicationName = (
  application: MicrosoftConnectionApplication,
): string => {
  const raw =
    typeof application === "string"
      ? application
      : (application.display_name ??
        application.name ??
        application.application ??
        "");
  const normalized = raw.toLowerCase().replace(/[\s.-]+/g, "_");
  return APPLICATION_LABELS[normalized] ?? raw;
};

export const sanitizeMicrosoftConnectionObject = (value: unknown): unknown => {
  if (Array.isArray(value)) return value.map(sanitizeMicrosoftConnectionObject);
  if (!value || typeof value !== "object") return value;

  return Object.fromEntries(
    Object.entries(value as Record<string, unknown>)
      .filter(([key, item]) => {
        const normalized = key.toLowerCase();
        if (FORBIDDEN_SECRET_KEYS.has(normalized)) return false;
        return !(
          typeof item === "string" && item.toLowerCase().startsWith("bearer ")
        );
      })
      .map(([key, item]) => [key, sanitizeMicrosoftConnectionObject(item)]),
  );
};

export const getMicrosoftAuthorizationUrl = (
  response: MicrosoftAuthorizeResponse,
): string =>
  response.authorization_url ?? response.data?.authorization_url ?? "";

export const isMicrosoftConnectionConnected = (
  status?: MicrosoftConnectionStatus,
): boolean =>
  status?.data?.connected === true ||
  (status?.status === "active" && Boolean(status?.connection_id));

export const getDisplayableMicrosoftIdentity = (
  value: unknown,
): string | undefined => {
  if (typeof value !== "string") return undefined;

  const trimmed = value.trim();
  if (!trimmed) return undefined;

  const normalized = trimmed.toLowerCase();
  if (["pending", "unknown", "null", "undefined"].includes(normalized)) {
    return undefined;
  }

  return trimmed;
};

export const getMicrosoftConnectionEmail = (
  status?: MicrosoftConnectionStatus,
): string =>
  [
    status?.data?.email,
    status?.data?.user_principal_name,
    status?.email,
    status?.user_principal_name,
  ]
    .map(getDisplayableMicrosoftIdentity)
    .find((identity): identity is string => Boolean(identity)) ?? "";

export const getMicrosoftAuthorizedApplications = (
  status?: MicrosoftConnectionStatus,
): string[] => {
  const applications =
    status?.data?.authorized_applications ??
    status?.data?.applications ??
    status?.authorized_applications ??
    status?.applications ??
    [];
  return Array.from(
    new Set(applications.map(getMicrosoftApplicationName).filter(Boolean)),
  );
};

export const isMicrosoftMissingPermissionResponse = (
  response: MicrosoftConnectionStatus,
): boolean =>
  response.error?.code === "MISSING_PERMISSION" &&
  response.metadata?.reconsent_required === true;

export type MicrosoftAuthorizationWindow = Window | null;

export const openMicrosoftAuthorizationPlaceholder =
  (): MicrosoftAuthorizationWindow => {
    const popup = window.open("", "_blank");
    if (!popup) return null;

    try {
      popup.document.title = "Connecting Microsoft";
      popup.document.body.innerHTML =
        "<p style='font-family: sans-serif'>Redirecting to Microsoft sign-in...</p>";
      popup.opener = null;
    } catch {
      // Ignore document write failures.
    }

    return popup;
  };

export const navigateMicrosoftAuthorizationWindow = (
  authorizationUrl: string,
  popup?: MicrosoftAuthorizationWindow,
): void => {
  if (popup && !popup.closed) {
    try {
      popup.location.href = authorizationUrl;
      return;
    } catch {
      // Fall through to opening a new tab or current-tab navigation.
    }
  }

  const opened = window.open(authorizationUrl, "_blank", "noopener,noreferrer");
  if (!opened) {
    window.location.assign(authorizationUrl);
  }
};

export const assignMicrosoftAuthorizationUrl =
  navigateMicrosoftAuthorizationWindow;

/**
 * Absolute URL to return the browser to once the Microsoft OAuth callback completes.
 *
 * The origin is required, not decorative. Microsoft posts the callback to the *backend*
 * origin, so a bare path is resolved by the browser against that origin instead of the
 * one the user started from. Where the SPA is served by the backend those are the same
 * and nobody notices; in split dev (Vite on :3000, API on :7860) the user lands on
 * :7860/flow/... and gets a JSON 404 from FastAPI.
 *
 * The backend only honours a return_url whose host matches the request host or is
 * loopback, so sending the origin stays within what it already validates.
 */
export const buildMicrosoftReturnPath = (): string =>
  `${window.location.origin}${window.location.pathname}${window.location.search}${window.location.hash}`;

export const getMicrosoftFlowIdFromLocation = (): string | undefined => {
  const match = window.location.pathname.match(/\/flows?\/([^/?#]+)/);
  return match?.[1];
};

export type MicrosoftReconsentTrigger = (payload: {
  flow_id?: string;
  return_url: string;
}) => void;

export const triggerMicrosoftRefreshPermissions = (
  response: MicrosoftConnectionStatus,
  triggerReconsent: MicrosoftReconsentTrigger,
): boolean => {
  if (!isMicrosoftMissingPermissionResponse(response)) return false;
  triggerReconsent({
    flow_id: getMicrosoftFlowIdFromLocation(),
    return_url: buildMicrosoftReturnPath(),
  });
  return true;
};
