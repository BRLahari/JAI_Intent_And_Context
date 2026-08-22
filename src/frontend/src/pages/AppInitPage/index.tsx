import { useContext, useEffect, useMemo } from "react";
import { Outlet } from "react-router-dom";
import { AuthContext } from "@/contexts/authContext";
import {
  useGetAuthSession,
  useGetAutoLogin,
} from "@/controllers/API/queries/auth";
import { useGetConfig } from "@/controllers/API/queries/config/use-get-config";
import { useGetBasicExamplesQuery } from "@/controllers/API/queries/flows/use-get-basic-examples";
import { useGetFoldersQuery } from "@/controllers/API/queries/folders/use-get-folders";
import { useGetTagsQuery } from "@/controllers/API/queries/store";
import { useGetGlobalVariables } from "@/controllers/API/queries/variables";
import { useGetVersionQuery } from "@/controllers/API/queries/version";
import { CustomLoadingPage } from "@/customization/components/custom-loading-page";
import { useCustomPrimaryLoading } from "@/customization/hooks/use-custom-primary-loading";
import useAuthStore from "@/stores/authStore";
import { useDarkStore } from "@/stores/darkStore";
import useFlowsManagerStore from "@/stores/flowsManagerStore";
import { LoadingPage } from "../LoadingPage";
import { isAppInitReady } from "./app-init-readiness";

export function AppInitPage() {
  const refreshStars = useDarkStore((state) => state.refreshStars);
  const refreshDiscordCount = useDarkStore(
    (state) => state.refreshDiscordCount,
  );
  const isLoading = useFlowsManagerStore((state) => state.isLoading);
  const { setUserData, storeApiKey } = useContext(AuthContext);
  const setIsAuthenticated = useAuthStore((state) => state.setIsAuthenticated);
  const setIsAdmin = useAuthStore((state) => state.setIsAdmin);
  const autoLogin = useAuthStore((state) => state.autoLogin);
  const isAuthenticated = useAuthStore((state) => state.isAuthenticated);

  const { isFetched: isLoaded } = useCustomPrimaryLoading();

  // Validate session on app init to restore auth state from HttpOnly cookies
  const { data: sessionData, isFetched: isSessionFetched } = useGetAuthSession({
    enabled: isLoaded,
  });

  const { isFetched } = useGetAutoLogin({ enabled: isLoaded });

  // Only fetch authenticated endpoints when user is authenticated
  // (either via auto-login or manual login)
  const isAuthReady = autoLogin === true || isAuthenticated;

  useGetVersionQuery({ enabled: isFetched });
  useGetConfig({ enabled: isFetched && isAuthReady });
  useGetGlobalVariables({ enabled: isFetched && isAuthReady });
  useGetTagsQuery({ enabled: isFetched && isAuthReady });
  useGetFoldersQuery({ enabled: isFetched && isAuthReady });
  // Gated like every other authenticated query above. Previously ungated, so `/login`
  // -- which renders under this component -- pulled every starter project before anyone
  // had signed in.
  const { isFetched: isExamplesFetched } = useGetBasicExamplesQuery({
    enabled: isFetched && isAuthReady,
  });

  // Update auth state when session data is available
  useEffect(() => {
    if (sessionData?.authenticated && sessionData.user) {
      setUserData(sessionData.user);
      setIsAuthenticated(true);
      setIsAdmin(sessionData.user.is_superuser || false);
      if (sessionData.store_api_key) {
        storeApiKey(sessionData.store_api_key);
      }
    } else if (sessionData && !sessionData.authenticated) {
      // Explicitly not authenticated
      setIsAuthenticated(false);
    }
  }, [sessionData]);

  useEffect(() => {
    if (isFetched) {
      refreshStars();
      refreshDiscordCount();
    }

    // No refetch on config here. It existed because the examples query used to run
    // before authentication and had to be redone once the authenticated config arrived.
    // The query is now gated on `isFetched && isAuthReady` -- the same condition
    // `useGetConfig` uses -- so the first fetch is already the authenticated one and a
    // second is a straight duplicate of an 866 kB response.
  }, [isFetched]);

  const isSessionReady = useMemo(
    () => isAuthenticated || autoLogin || isSessionFetched,
    [autoLogin, isSessionFetched, isAuthenticated],
  );

  // Auto-login is "complete" if:
  // - The query actually ran (isFetched), OR
  // - We're already authenticated (so we skipped auto-login intentionally)
  const isAutoLoginComplete = isFetched || isAuthenticated;

  const isReady = isAppInitReady({
    isAutoLoginComplete,
    isSessionReady: Boolean(isSessionReady),
    isAuthReady,
    isExamplesFetched,
  });

  return (
    <>
      {isLoaded ? (
        (isLoading || !isReady) && <LoadingPage overlay />
      ) : (
        <CustomLoadingPage />
      )}
      {isReady && <Outlet />}
    </>
  );
}
