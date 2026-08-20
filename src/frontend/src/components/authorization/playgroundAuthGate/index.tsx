import { useContext, useEffect, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { AuthContext } from "@/contexts/authContext";
import {
  useGetAuthSession,
  useGetAutoLogin,
} from "@/controllers/API/queries/auth";
import { useGetVersionQuery } from "@/controllers/API/queries/version";
import { LoadingPage } from "@/pages/LoadingPage";
import useAuthStore from "@/stores/authStore";
import type { Users } from "@/types/api";
import { loginRedirectTarget } from "./login-redirect-target";

export function PlaygroundAuthGate({
  children,
}: {
  children: React.ReactNode;
}) {
  const location = useLocation();
  const { setUserData, storeApiKey } = useContext(AuthContext);
  const setIsAuthenticated = useAuthStore((state) => state.setIsAuthenticated);
  const setIsAdmin = useAuthStore((state) => state.setIsAdmin);
  const autoLogin = useAuthStore((state) => state.autoLogin);
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);

  const [sessionProcessed, setSessionProcessed] = useState(false);

  const { data: sessionData, isFetched: isSessionFetched } =
    useGetAuthSession();
  const { isFetched: isAutoLoginFetched } = useGetAutoLogin();

  const canLoadVersion = isAutoLoginFetched || isAuthenticated;
  useGetVersionQuery({ enabled: canLoadVersion });

  useEffect(() => {
    if (!isSessionFetched) return;

    if (sessionData?.authenticated && sessionData.user) {
      // Set in both AuthContext (for components using useContext) and Zustand
      // store (for hooks like useGetFlowId and isAuthenticatedPlayground).
      // Both must be kept in sync — clearing one without the other causes stale state.
      const user = sessionData.user as Users;
      setUserData(user);
      useAuthStore.getState().setUserData(user);
      setIsAuthenticated(true);
      setIsAdmin(sessionData.user.is_superuser || false);
      if (sessionData.store_api_key) {
        storeApiKey(sessionData.store_api_key);
      }
    } else if (sessionData && !sessionData.authenticated) {
      setIsAuthenticated(false);
    }
    setSessionProcessed(true);
  }, [sessionData, isSessionFetched]);

  const isAuthCheckComplete =
    (isAutoLoginFetched || isAuthenticated) && sessionProcessed;

  if (!isAuthCheckComplete) {
    return <LoadingPage />;
  }

  if (autoLogin === false && !isAuthenticated) {
    return (
      <Navigate
        to={loginRedirectTarget(location.pathname, location.search)}
        replace
      />
    );
  }

  return <>{children}</>;
}
