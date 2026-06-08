import type { UseMutationResult } from "@tanstack/react-query";
import type { AxiosResponseHeaders, RawAxiosResponseHeaders } from "axios";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceRunMemoryExportRequest {
  runId: string;
  format?: "json";
}

export interface WorkspaceRunMemoryExportResponse {
  data: Blob;
  headers: RawAxiosResponseHeaders | AxiosResponseHeaders;
}

export const useGetWorkspaceRunMemoryExport: useMutationFunctionType<
  undefined,
  WorkspaceRunMemoryExportRequest,
  WorkspaceRunMemoryExportResponse
> = (options?) => {
  const { mutate } = UseRequestProcessor();

  const getRunMemoryExportFn = async (
    payload: WorkspaceRunMemoryExportRequest,
  ): Promise<WorkspaceRunMemoryExportResponse> => {
    const { runId, format = "json" } = payload;
    const response = await api.get<Blob>(
      `${getURL("WORKSPACE")}/runs/${runId}/memory/export`,
      {
        params: { format },
        responseType: "blob",
      },
    );

    // The response is a sanitized memory ledger; do not reconstruct redacted values in the frontend.
    return {
      data: response.data,
      headers: response.headers,
    };
  };

  const mutation: UseMutationResult<
    WorkspaceRunMemoryExportResponse,
    Error,
    WorkspaceRunMemoryExportRequest
  > = mutate(["useGetWorkspaceRunMemoryExport"], getRunMemoryExportFn, {
    retry: false,
    ...options,
  });

  return mutation;
};
