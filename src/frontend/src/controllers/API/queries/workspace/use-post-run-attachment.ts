import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { isUuidEvidenceScopeId } from "@/utils/evidenceScope";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceRunAttachmentRequest {
  runId?: string;
  sourceFlowId?: string;
  file: File;
  purpose?: string;
  evidenceScopeId?: string;
}

export interface WorkspaceRunAttachmentResponse {
  id: string;
  filename: string;
  mimeType?: string | null;
  sizeBytes: number;
  createdAt: string;
  uri: string;
  filePath: string;
}

export const usePostWorkspaceRunAttachment: useMutationFunctionType<
  undefined,
  WorkspaceRunAttachmentRequest,
  WorkspaceRunAttachmentResponse
> = (options?) => {
  const { mutate, queryClient } = UseRequestProcessor();

  const postRunAttachmentFn = async (
    payload: WorkspaceRunAttachmentRequest,
  ): Promise<WorkspaceRunAttachmentResponse> => {
    const { runId, sourceFlowId, file, purpose, evidenceScopeId } = payload;
    const formData = new FormData();

    formData.append("file", file);

    if (purpose !== undefined) {
      formData.append("purpose", purpose);
    }

    if (isUuidEvidenceScopeId(evidenceScopeId)) {
      // The UI layout doc names this value `evidenceScopeId`, but the FastAPI
      // multipart form currently accepts `evidence_scope_id` without a
      // camelCase alias.
      formData.append("evidence_scope_id", evidenceScopeId);
    }

    if (!runId && !sourceFlowId) {
      throw new Error(
        "A runId or sourceFlowId is required to upload workspace attachments.",
      );
    }

    const uploadPath = runId
      ? `${getURL("WORKSPACE")}/runs/${runId}/attachments`
      : `${getURL("WORKSPACE")}/shared/flows/${sourceFlowId}/attachments`;

    const response = await api.post<WorkspaceRunAttachmentResponse>(
      uploadPath,
      formData,
    );
    const { id, filename, mimeType, sizeBytes, createdAt, uri, filePath } =
      response.data;
    const runtimeFilePath = filePath ?? uri;

    return {
      id,
      filename,
      mimeType,
      sizeBytes,
      createdAt,
      uri: uri ?? runtimeFilePath,
      filePath: runtimeFilePath,
    };
  };

  const mutation: UseMutationResult<
    WorkspaceRunAttachmentResponse,
    Error,
    WorkspaceRunAttachmentRequest
  > = mutate(["usePostWorkspaceRunAttachment"], postRunAttachmentFn, {
    onSettled: (_data, _error, variables) => {
      const attachmentVariables = variables as
        | WorkspaceRunAttachmentRequest
        | undefined;
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunDetail", attachmentVariables?.runId],
      });
      queryClient.invalidateQueries({
        queryKey: ["useGetWorkspaceRunMessages", attachmentVariables?.runId],
      });
    },
    ...options,
  });

  return mutation;
};
