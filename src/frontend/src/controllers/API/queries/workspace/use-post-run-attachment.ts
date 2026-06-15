import type { UseMutationResult } from "@tanstack/react-query";
import type { useMutationFunctionType } from "@/types/api";
import { isUuidEvidenceScopeId } from "@/utils/evidenceScope";
import { api } from "../../api";
import { getURL } from "../../helpers/constants";
import { UseRequestProcessor } from "../../services/request-processor";

export interface WorkspaceRunAttachmentRequest {
  runId: string;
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
    const { runId, file, purpose, evidenceScopeId } = payload;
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

    const response = await api.post<WorkspaceRunAttachmentResponse>(
      `${getURL("WORKSPACE")}/runs/${runId}/attachments`,
      formData,
    );
    const { id, filename, mimeType, sizeBytes, createdAt } = response.data;

    return { id, filename, mimeType, sizeBytes, createdAt };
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
