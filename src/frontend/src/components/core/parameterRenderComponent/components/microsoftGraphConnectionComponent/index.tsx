import { memo, useEffect, useMemo } from "react";
import { Button } from "@/components/ui/button";
import {
  useGetMicrosoftConnectionSlot,
  usePostMicrosoftAuthorize,
  usePostMicrosoftReconsent,
  type MicrosoftAuthorizeResponse,
} from "@/controllers/API/queries/microsoft";
import {
  buildMicrosoftReturnPath,
  getMicrosoftApplicationName,
  getMicrosoftAuthorizationUrl,
  getMicrosoftAuthorizedApplications,
  getMicrosoftConnectionEmail,
  getMicrosoftFlowIdFromLocation,
  sanitizeMicrosoftConnectionObject,
} from "@/utils/microsoft/connection";
import type { InputProps } from "../../types";

const DEFAULT_APPLICATIONS = [
  "Outlook",
  "Calendar",
  "OneDrive",
  "PowerPoint",
  "Power BI",
  "Fabric",
  "Dataverse",
  "Dynamics",
];

export const MicrosoftGraphConnectionComponent = ({
  value,
  handleOnNewValue,
}: InputProps<string, object>) => {
  const connectionSlot = typeof value === "string" && value ? value : "default";
  const flowId = getMicrosoftFlowIdFromLocation();
  const slotQuery = useGetMicrosoftConnectionSlot({ connectionSlot, flowId });
  const authorize = usePostMicrosoftAuthorize({ connectionSlot, flowId });
  const reconsent = usePostMicrosoftReconsent({ connectionSlot, flowId });

  const status = slotQuery.data;
  const connected = status?.data?.connected === true;
  const email = getMicrosoftConnectionEmail(status);
  const applications = getMicrosoftAuthorizedApplications(status);
  const displayApplications = applications.length
    ? applications
    : DEFAULT_APPLICATIONS;

  useEffect(() => {
    const sanitized = sanitizeMicrosoftConnectionObject({
      microsoft_connection_slot: connectionSlot,
      connection_slot: connectionSlot,
      connected,
      email,
      authorized_applications: displayApplications.map(
        getMicrosoftApplicationName,
      ),
    });
    handleOnNewValue(
      { value: connectionSlot, connection: sanitized },
      { skipSnapshot: true },
    );
  }, [
    connectionSlot,
    connected,
    email,
    displayApplications.join("|"),
    handleOnNewValue,
  ]);

  const buttonLabel = useMemo(() => {
    if (authorize.isPending || reconsent.isPending) return "Connecting...";
    if (authorize.isError || reconsent.isError || status?.ok === false)
      return "Connection failed";
    return connected ? "Refresh permissions" : "Connect Microsoft";
  }, [
    authorize.isPending,
    authorize.isError,
    reconsent.isPending,
    reconsent.isError,
    status?.ok,
    connected,
  ]);

  const followAuthorizationUrl = (response: MicrosoftAuthorizeResponse) => {
    const authorizationUrl = getMicrosoftAuthorizationUrl(response);
    // OAuth must return to the same canvas path, so navigate the current browsing context.
    if (authorizationUrl) {
      window.dispatchEvent(
        new CustomEvent("langflow:microsoft-authorization", {
          detail: { authorizationUrl },
        }),
      );
      window.location.assign(authorizationUrl);
    }
  };

  const payload = { flow_id: flowId, return_path: buildMicrosoftReturnPath() };

  return (
    <div
      className="flex w-full flex-col gap-2 rounded-md border border-border p-3"
      data-testid="microsoft-graph-connection"
    >
      <div className="text-sm font-medium">
        {connected && email ? `${email} connected` : "Not connected"}
      </div>
      <div className="text-xs text-muted-foreground">
        Authorized: {displayApplications.join(", ")}
      </div>
      <div className="flex gap-2">
        <Button
          size="xs"
          variant="primary"
          loading={authorize.isPending || reconsent.isPending}
          onClick={() => {
            if (connected)
              reconsent.mutate(payload, { onSuccess: followAuthorizationUrl });
            else
              authorize.mutate(payload, { onSuccess: followAuthorizationUrl });
          }}
        >
          {buttonLabel}
        </Button>
        {connected && (
          <Button
            size="xs"
            variant="outline"
            onClick={() =>
              reconsent.mutate(payload, { onSuccess: followAuthorizationUrl })
            }
          >
            Reconnect Microsoft
          </Button>
        )}
      </div>
    </div>
  );
};

export default memo(MicrosoftGraphConnectionComponent);
