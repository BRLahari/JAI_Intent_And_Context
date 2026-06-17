import { renderHook } from "@testing-library/react";
import { v5 as uuidv5 } from "uuid";
import useAuthStore from "@/stores/authStore";
import { useUtilityStore } from "@/stores/utilityStore";
import {
  computeConversationIdentity,
  useConversationIdentity,
} from "./useConversationIdentity";

const SOURCE_FLOW_ID = "source-flow-1";
const USER_ID = "user-1";
const CLIENT_ID = "client-1";

describe("useConversationIdentity", () => {
  beforeEach(() => {
    useUtilityStore.setState({ clientId: CLIENT_ID });
    useAuthStore.setState({
      isAuthenticated: false,
      autoLogin: true,
      userData: null,
    });
  });

  it("computes virtualFlowId from the authenticated real user id", () => {
    useAuthStore.setState({
      isAuthenticated: true,
      autoLogin: false,
      userData: { id: USER_ID } as never,
    });

    const { result } = renderHook(() =>
      useConversationIdentity(SOURCE_FLOW_ID),
    );

    expect(result.current.virtualFlowId).toBe(
      uuidv5(`${USER_ID}_${SOURCE_FLOW_ID}`, uuidv5.DNS),
    );
    expect(result.current.identityMode).toBe("authenticated");
  });

  it("computes virtualFlowId from client_id for anonymous or AUTO_LOGIN users", () => {
    const { result } = renderHook(() =>
      useConversationIdentity(SOURCE_FLOW_ID),
    );

    expect(result.current.virtualFlowId).toBe(
      uuidv5(`${CLIENT_ID}_${SOURCE_FLOW_ID}`, uuidv5.DNS),
    );
    expect(result.current.identityMode).toBe("client");
  });

  it("keeps the canonical sourceFlowId in the identity instead of a stale route id", () => {
    const routeFlowId = "stale-route-flow";
    const canonicalSourceFlowId = SOURCE_FLOW_ID;

    const routeIdentity = computeConversationIdentity({
      sourceFlowId: routeFlowId,
      clientId: CLIENT_ID,
      isAuthenticated: false,
      autoLogin: true,
    });
    const canonicalIdentity = computeConversationIdentity({
      sourceFlowId: canonicalSourceFlowId,
      clientId: CLIENT_ID,
      isAuthenticated: false,
      autoLogin: true,
    });

    expect(canonicalIdentity.sourceFlowId).toBe(canonicalSourceFlowId);
    expect(canonicalIdentity.virtualFlowId).toBe(
      uuidv5(`${CLIENT_ID}_${canonicalSourceFlowId}`, uuidv5.DNS),
    );
    expect(canonicalIdentity.virtualFlowId).not.toBe(
      routeIdentity.virtualFlowId,
    );
  });

  it("uses the virtualFlowId as default session id with display title only", () => {
    const identity = computeConversationIdentity({
      sourceFlowId: SOURCE_FLOW_ID,
      clientId: CLIENT_ID,
      isAuthenticated: false,
      autoLogin: true,
    });

    expect(identity.defaultSessionId).toBe(identity.virtualFlowId);
    expect(identity.defaultSessionTitle).toBe("Default Session");
  });
});
