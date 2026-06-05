import type { UseMutationResult } from "@tanstack/react-query";
import type { AxiosResponseHeaders, RawAxiosResponseHeaders } from "axios";
import type { useMutationFunctionType } from "@/types/api";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceRunExportRequest {
  runId: string;
  format?: "json" | "markdown";
}

export interface WorkspaceRunExportResponse {
  data: Blob;
  headers: RawAxiosResponseHeaders | AxiosResponseHeaders;
}

export const useGetWorkspaceRunExport: useMutationFunctionType<
  undefined,
  WorkspaceRunExportRequest,
  WorkspaceRunExportResponse
> = (options?) => {
  const { mutate } = UseRequestProcessor();

  const getRunExportFn = async (
    payload: WorkspaceRunExportRequest,
  ): Promise<WorkspaceRunExportResponse> => {
    const { runId, format } = payload;
    const response = await api.get<Blob>(
      `${getURL("WORKSPACE")}/runs/${runId}/export`,
      {
        params: { format },
        responseType: "blob",
      },
    );

    return {
      data: response.data,
      headers: response.headers,
    };
  };

  const mutation: UseMutationResult<
    WorkspaceRunExportResponse,
    Error,
    WorkspaceRunExportRequest
  > = mutate(["useGetWorkspaceRunExport"], getRunExportFn, {
    retry: false,
    ...options,
  });

  return mutation;
};
