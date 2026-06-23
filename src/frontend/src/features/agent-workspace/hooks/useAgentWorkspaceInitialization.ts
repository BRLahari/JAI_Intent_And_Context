import { useEffect, useRef, useState } from "react";
import { useGetFlow } from "@/controllers/API/queries/flows/use-get-flow";
import useFlowsManagerStore from "@/stores/flowsManagerStore";
import type { FlowType } from "@/types/flow";
import { getInputsAndOutputs } from "@/utils/storeUtils";

export type AgentWorkspaceInitializationState = {
  flow?: FlowType;
  flowName: string;
  agentName: string;
  sourceFlowId: string;
  isInitializationLoading: boolean;
  initializationError: unknown;
  isInvalidWorkspace: boolean;
};

export const useAgentWorkspaceInitialization = (
  workspaceId?: string,
): AgentWorkspaceInitializationState => {
  const { mutateAsync: getFlow } = useGetFlow();
  const setCurrentFlow = useFlowsManagerStore((state) => state.setCurrentFlow);
  const requestRef = useRef(0);
  const [flow, setFlow] = useState<FlowType>();
  const [isInitializationLoading, setIsInitializationLoading] = useState(true);
  const [initializationError, setInitializationError] = useState<unknown>(null);
  const [isInvalidWorkspace, setIsInvalidWorkspace] = useState(false);

  useEffect(() => {
    let mounted = true;
    const requestId = requestRef.current + 1;
    requestRef.current = requestId;

    setFlow(undefined);
    setInitializationError(null);
    setIsInvalidWorkspace(false);
    setIsInitializationLoading(true);

    const initialize = async () => {
      try {
        if (!workspaceId) {
          if (mounted && requestRef.current === requestId) {
            setIsInvalidWorkspace(true);
          }
          return;
        }

        // Agent Workspace intentionally initializes from the public/shared flow
        // route only; owner/private workspace APIs are handled outside this page.
        const loadedFlow = await getFlow({ id: workspaceId, public: true });
        const { inputs, outputs } = getInputsAndOutputs(
          loadedFlow?.data?.nodes || [],
        );
        const isValidWorkspace =
          loadedFlow?.access_type === "PUBLIC" &&
          inputs.length > 0 &&
          outputs.length > 0;

        if (!mounted || requestRef.current !== requestId) {
          return;
        }

        if (!isValidWorkspace) {
          setIsInvalidWorkspace(true);
          return;
        }

        setFlow(loadedFlow);
        setCurrentFlow(loadedFlow);
        document.title = `${loadedFlow.name} · Agent Workspace`;
      } catch (error) {
        if (mounted && requestRef.current === requestId) {
          const status =
            typeof error === "object" &&
            error !== null &&
            "response" in error &&
            typeof error.response === "object" &&
            error.response !== null &&
            "status" in error.response &&
            error.response.status;

          if (status === 404) {
            setIsInvalidWorkspace(true);
          }
          setInitializationError(error);
        }
      } finally {
        if (mounted && requestRef.current === requestId) {
          setIsInitializationLoading(false);
        }
      }
    };

    void initialize();

    return () => {
      mounted = false;
    };
    // Initialization is keyed by the route id. The API mutation and store setter are
    // stable in production, but tests often provide fresh function references per render.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [workspaceId]);

  const flowName = flow?.name ?? "";

  return {
    flow,
    flowName,
    agentName: flowName,
    sourceFlowId: workspaceId ?? "",
    isInitializationLoading,
    initializationError,
    isInvalidWorkspace,
  };
};
