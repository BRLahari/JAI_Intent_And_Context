import { memo, useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  type MicrosoftAuthorizeResponse,
  useDeleteMicrosoftConnectionSlot,
  useGetMicrosoftConnectionSlot,
  usePostMicrosoftAuthorize,
  usePostMicrosoftReconsent,
} from "@/controllers/API/queries/microsoft";
import {
  buildMicrosoftReturnPath,
  getDisplayableMicrosoftIdentity,
  getMicrosoftAuthorizationUrl,
  getMicrosoftAuthorizedApplications,
  getMicrosoftConnectionEmail,
  getMicrosoftFlowIdFromLocation,
  isMicrosoftConnectionConnected,
  type MicrosoftAuthorizationWindow,
  navigateMicrosoftAuthorizationWindow,
  openMicrosoftAuthorizationPlaceholder,
  sanitizeMicrosoftConnectionObject,
} from "@/utils/microsoft/connection";
import type { InputProps } from "../../types";

type SafeMicrosoftConnection = {
  connection_slot: string;
  connection_id: unknown;
  tenant_id?: unknown;
  status: unknown;
  email?: unknown;
  granted_scopes?: unknown;
  authorized_applications: unknown[];
  expires_at?: unknown;
};

const SAFE_CONNECTION_FIELDS = [
  "connection_slot",
  "connection_id",
  "tenant_id",
  "status",
  "email",
  "granted_scopes",
  "authorized_applications",
  "expires_at",
] as const;

const pickFirstDefined = (...values: unknown[]): unknown =>
  values.find((item) => item !== undefined);

const asArray = (value: unknown): unknown[] =>
  Array.isArray(value) ? value : [];

const serializeMicrosoftConnectionPayload = (payload: unknown): string =>
  JSON.stringify(payload);

const getSerializedMicrosoftConnectionPayload = (value: unknown): string => {
  if (!value || typeof value !== "object") {
    return "";
  }

  const submittedValue = value as { connection?: unknown; value?: unknown };
  if (!("connection" in submittedValue) || !("value" in submittedValue)) {
    return "";
  }

  return serializeMicrosoftConnectionPayload({
    value: submittedValue.value,
    connection: submittedValue.connection,
  });
};

const buildSafeMicrosoftConnection = (
  status: ReturnType<typeof sanitizeMicrosoftConnectionObject>,
  connectionSlot: string,
  connected: boolean,
): SafeMicrosoftConnection => {
  const sanitized =
    status && typeof status === "object"
      ? (status as Record<string, unknown>)
      : {};
  const data =
    sanitized.data && typeof sanitized.data === "object"
      ? (sanitized.data as Record<string, unknown>)
      : {};

  if (!connected) {
    return {
      connection_slot: connectionSlot,
      status: "missing",
      connection_id: null,
      authorized_applications: [],
    };
  }

  const connection = Object.fromEntries(
    SAFE_CONNECTION_FIELDS.map((field) => [
      field,
      field === "connection_slot"
        ? pickFirstDefined(
            sanitized.connection_slot,
            data.connection_slot,
            data.microsoft_connection_slot,
            connectionSlot,
          )
        : pickFirstDefined(sanitized[field], data[field]),
    ]).filter(([, item]) => item !== undefined),
  ) as SafeMicrosoftConnection;

  connection.connection_slot = connectionSlot;
  connection.connection_id = connection.connection_id ?? null;
  connection.status = connection.status ?? "active";
  connection.authorized_applications = asArray(
    connection.authorized_applications,
  );

  return connection;
};

const getNonEmptyString = (value: unknown): string | undefined =>
  typeof value === "string" && value ? value : undefined;

const getMicrosoftConnectionSlotValue = (value: unknown): string => {
  const stringValue = getNonEmptyString(value);
  if (stringValue) {
    return stringValue;
  }

  // A slot set in the flow JSON arrives as a plain string; one written back by this
  // widget after connecting arrives as the sanitized connection object.
  if (typeof value === "string") {
    return getNonEmptyString(value) ?? "default";
  }

  if (!value || typeof value !== "object") {
    return "default";
  }

  const connectionValue = value as {
    value?: unknown;
    connection_slot?: unknown;
  };

  return (
    getNonEmptyString(connectionValue.value) ??
    getNonEmptyString(connectionValue.connection_slot) ??
    "default"
  );
};

/**
 * The slot this node owns, preferring the name the user set over the widget's own value.
 *
 * A flow needs one connection per Microsoft service, but this widget's value only becomes
 * a real slot name once a connection exists -- before that it is the "default" placeholder
 * for every node. Reading the sibling `slot_name` field is what lets a second connection
 * be created at all: without it every connection node authorizes "default", silently
 * replacing the previous one.
 */
const getConfiguredSlot = (
  value: unknown,
  nodeClass?: { template?: Record<string, { value?: unknown }> },
): string => {
  const named = getNonEmptyString(nodeClass?.template?.slot_name?.value);
  return named ?? getMicrosoftConnectionSlotValue(value);
};

export const MicrosoftGraphConnectionComponent = ({
  value,
  handleOnNewValue,
  nodeClass,
}: InputProps<string, object>) => {
  const connectionSlot = getConfiguredSlot(value, nodeClass);
  const flowId = getMicrosoftFlowIdFromLocation();
  const slotQuery = useGetMicrosoftConnectionSlot({ connectionSlot, flowId });
  const authorize = usePostMicrosoftAuthorize({ connectionSlot, flowId });
  const reconsent = usePostMicrosoftReconsent({ connectionSlot, flowId });
  const disconnect = useDeleteMicrosoftConnectionSlot({
    connectionSlot,
    flowId,
  });

  const status = slotQuery.data;
  const safeStatus = useMemo(
    () => sanitizeMicrosoftConnectionObject(status),
    [status],
  );
  const connected = isMicrosoftConnectionConnected(status);
  const statusValue = String(
    status?.status ?? status?.data?.status ?? "",
  ).toLowerCase();
  const pending = statusValue === "pending" && !connected;
  const email = getMicrosoftConnectionEmail(status);
  const displayableEmail = getDisplayableMicrosoftIdentity(email) ?? "";
  const connectionStatusLabel = connected
    ? "Connected"
    : pending
      ? "Connecting Microsoft..."
      : "Not connected";
  const applications = getMicrosoftAuthorizedApplications(status);
  const authorizedApplicationsLabel = applications.length
    ? `Authorized: ${applications.join(", ")}`
    : connected
      ? "Connected. No application-specific permissions reported yet."
      : "No Microsoft applications authorized yet.";
  const [authorizeMessage, setAuthorizeMessage] = useState("");
  const [authorizationInProgress, setAuthorizationInProgress] = useState(false);
  const authorizationStartedAtRef = useRef<number | null>(null);
  const authorizationWindowRef = useRef<MicrosoftAuthorizationWindow>(null);
  const handleOnNewValueRef = useRef(handleOnNewValue);
  const safeConnection = useMemo(
    () => buildSafeMicrosoftConnection(safeStatus, connectionSlot, connected),
    [safeStatus, connectionSlot, connected],
  );
  const submittedPayload = useMemo(
    () => ({ value: connectionSlot, connection: safeConnection }),
    [connectionSlot, safeConnection],
  );
  const submittedPayloadKey = useMemo(
    () => serializeMicrosoftConnectionPayload(submittedPayload),
    [submittedPayload],
  );
  const currentValuePayloadKey = useMemo(
    () => getSerializedMicrosoftConnectionPayload(value),
    [value],
  );
  const lastSubmittedPayloadKeyRef = useRef<string>(currentValuePayloadKey);

  useEffect(() => {
    handleOnNewValueRef.current = handleOnNewValue;
  }, [handleOnNewValue]);

  useEffect(() => {
    if (submittedPayloadKey === currentValuePayloadKey) {
      lastSubmittedPayloadKeyRef.current = submittedPayloadKey;
      return;
    }

    if (submittedPayloadKey === lastSubmittedPayloadKeyRef.current) {
      return;
    }

    lastSubmittedPayloadKeyRef.current = submittedPayloadKey;
    handleOnNewValueRef.current(submittedPayload, { skipSnapshot: true });
  }, [currentValuePayloadKey, submittedPayload, submittedPayloadKey]);

  const buttonLabel = useMemo(() => {
    if (authorize.isPending || reconsent.isPending || disconnect.isPending)
      return "Connecting";
    if (
      authorize.isError ||
      reconsent.isError ||
      disconnect.isError ||
      status?.ok === false
    )
      return "Connection failed";
    return connected ? "Refresh permissions" : "Connect Microsoft";
  }, [
    authorize.isPending,
    authorize.isError,
    reconsent.isPending,
    reconsent.isError,
    disconnect.isPending,
    disconnect.isError,
    status?.ok,
    connected,
  ]);

  const closeAuthorizationWindow = () => {
    const popup = authorizationWindowRef.current;
    authorizationWindowRef.current = null;

    if (popup && !popup.closed) {
      try {
        popup.close();
      } catch {
        // Ignore close failures.
      }
    }
  };

  const startSlotRefresh = () => {
    authorizationStartedAtRef.current = Date.now();
    setAuthorizationInProgress(true);
    slotQuery.refetch?.();
  };

  const stopSlotRefresh = () => {
    authorizationStartedAtRef.current = null;
    setAuthorizationInProgress(false);
  };

  const setAuthorizationResult = (response: MicrosoftAuthorizeResponse) => {
    const authorizationUrl = getMicrosoftAuthorizationUrl(response);
    if (authorizationUrl) {
      window.dispatchEvent(
        new CustomEvent("langflow:microsoft-authorization", {
          detail: { authorizationUrl },
        }),
      );
      navigateMicrosoftAuthorizationWindow(
        authorizationUrl,
        authorizationWindowRef.current,
      );
      authorizationWindowRef.current = null;
      startSlotRefresh();
      return;
    }

    closeAuthorizationWindow();
    stopSlotRefresh();
    setAuthorizeMessage(
      response.error?.message ||
        (response.ok === false
          ? "Microsoft live OAuth is not configured. Missing client_id/client_secret/redirect_uri."
          : "Microsoft connection is active, but no OAuth redirect is required."),
    );
  };

  const getErrorMessage = (error: unknown): string => {
    const responseData =
      error && typeof error === "object" && "response" in error
        ? (error as { response?: { data?: unknown } }).response?.data
        : undefined;
    const data =
      responseData && typeof responseData === "object"
        ? (responseData as {
            detail?: unknown;
            error?: { message?: unknown };
            message?: unknown;
          })
        : undefined;
    const detail = typeof data?.detail === "string" ? data.detail : "";
    const message =
      typeof data?.error?.message === "string"
        ? data.error.message
        : typeof data?.message === "string"
          ? data.message
          : "";
    const combined = `${detail} ${message}`.toLowerCase();
    if (
      combined.includes("client_id") ||
      combined.includes("client secret") ||
      combined.includes("client_secret") ||
      combined.includes("redirect_uri")
    ) {
      return "Microsoft live OAuth is not configured. Missing client_id/client_secret/redirect_uri.";
    }
    return message || detail || "Microsoft connection authorization failed.";
  };

  const payload = { flow_id: flowId, return_url: buildMicrosoftReturnPath() };

  const beginAuthorization = (
    mutation: typeof authorize | typeof reconsent,
  ) => {
    setAuthorizeMessage("");
    authorizationWindowRef.current = openMicrosoftAuthorizationPlaceholder();
    mutation.mutate(payload, {
      onSuccess: setAuthorizationResult,
      onError: (error) => {
        closeAuthorizationWindow();
        stopSlotRefresh();
        setAuthorizeMessage(getErrorMessage(error));
      },
    });
  };

  useEffect(() => {
    if (!authorizationInProgress) return;

    const interval = window.setInterval(() => {
      if (
        authorizationStartedAtRef.current &&
        Date.now() - authorizationStartedAtRef.current > 120_000
      ) {
        stopSlotRefresh();
        return;
      }

      slotQuery.refetch?.();
    }, 2000);

    return () => window.clearInterval(interval);
  }, [authorizationInProgress, slotQuery.refetch]);

  useEffect(() => {
    if (connected) stopSlotRefresh();
  }, [connected]);

  useEffect(() => {
    const handler = () => {
      if (document.visibilityState === "visible") slotQuery.refetch?.();
    };
    document.addEventListener("visibilitychange", handler);
    window.addEventListener("focus", handler);
    return () => {
      document.removeEventListener("visibilitychange", handler);
      window.removeEventListener("focus", handler);
    };
  }, [slotQuery.refetch]);

  return (
    <div
      className="flex w-full flex-col gap-2 rounded-md border border-border p-3"
      data-testid="microsoft-graph-connection"
    >
      <div className="min-w-0">
        <div
          className="text-sm font-medium"
          data-testid="microsoft-graph-connection-status"
        >
          {connectionStatusLabel}
        </div>
        {connected && displayableEmail && (
          <div
            className="mt-1 min-w-0 max-w-full text-xs text-muted-foreground [overflow-wrap:anywhere]"
            data-testid="microsoft-graph-connection-identity"
            title={displayableEmail}
          >
            {displayableEmail}
          </div>
        )}
      </div>
      <div
        className="min-w-0 break-words text-xs text-muted-foreground"
        data-testid="microsoft-graph-connection-authorized-apps"
      >
        {authorizedApplicationsLabel}
      </div>
      <div
        className="flex w-full flex-wrap gap-2"
        data-testid="microsoft-graph-connection-actions"
      >
        <Button
          size="xs"
          variant="primary"
          loading={
            authorize.isPending || reconsent.isPending || disconnect.isPending
          }
          onClick={() => {
            beginAuthorization(connected ? reconsent : authorize);
          }}
        >
          {buttonLabel}
        </Button>
        {connected && (
          <Button
            size="xs"
            variant="outline"
            onClick={() => {
              closeAuthorizationWindow();
              stopSlotRefresh();
              disconnect.mutate(undefined);
            }}
          >
            Disconnect
          </Button>
        )}
      </div>
      {authorizeMessage && (
        <div className="text-xs text-destructive">{authorizeMessage}</div>
      )}
    </div>
  );
};

export default memo(MicrosoftGraphConnectionComponent);
