import { getURL } from "../../helpers/constants";

export const MICROSOFT_CONNECTION_QUERY_KEY = "useGetMicrosoftConnectionSlot";

export const microsoftConnectionSlotUrl = (connectionSlot: string) =>
  `${getURL("MICROSOFT")}/connection-slots/${encodeURIComponent(connectionSlot)}`;
