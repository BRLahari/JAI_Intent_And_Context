import { useTranslation } from "react-i18next";
import { DATASTAX_DOCS_URL, DOCS_URL } from "@/constants/constants";
import { useLogout } from "@/controllers/API/queries/auth";
import { useCanAccessGroupPage } from "@/controllers/API/queries/rbac";
import { CustomProfileIcon } from "@/customization/components/custom-profile-icon";
import { ENABLE_DATASTAX_LANGFLOW } from "@/customization/feature-flags";
import { useCustomNavigate } from "@/customization/hooks/use-custom-navigate";
import useAuthStore from "@/stores/authStore";
import { useDarkStore } from "@/stores/darkStore";
import { useUtilityStore } from "@/stores/utilityStore";
import { cn, stripReleaseStageFromVersion } from "@/utils/utils";
import {
  HeaderMenu,
  HeaderMenuItemButton,
  HeaderMenuItemLink,
  HeaderMenuItems,
  HeaderMenuToggle,
} from "../HeaderMenu";
import ThemeButtons from "../ThemeButtons";

export type AccountMenuProps = {
  showUsername?: boolean;
  menuPosition?: "left" | "right";
  triggerClassName?: string;
};

export const AccountMenu = ({
  showUsername = false,
  menuPosition = "right",
  triggerClassName,
}: AccountMenuProps = {}) => {
  const { t } = useTranslation();
  const version = useDarkStore((state) => state.version);
  const latestVersion = useDarkStore((state) => state.latestVersion);
  const navigate = useCustomNavigate();
  const { mutate: mutationLogout } = useLogout();
  const hideLogoutButton = useUtilityStore((state) => state.hideLogoutButton);
  const canAccessGroupPageQuery = useCanAccessGroupPage() as {
    data?: unknown;
  };
  const canShowGroupPage = Boolean(canAccessGroupPageQuery.data);

  const { isAdmin, autoLogin, username } = useAuthStore((state) => ({
    isAdmin: state.isAdmin,
    autoLogin: state.autoLogin,
    username: state.userData?.username,
  }));

  const handleLogout = () => {
    mutationLogout();
  };

  const hasVersionDetails =
    version.trim().length > 0 && latestVersion.trim().length > 0;
  const isLatestVersion = (() => {
    if (!hasVersionDetails) return false;

    const currentBaseVersion = stripReleaseStageFromVersion(version);
    const latestBaseVersion = stripReleaseStageFromVersion(latestVersion);

    return currentBaseVersion === latestBaseVersion;
  })();

  return (
    <HeaderMenu>
      <HeaderMenuToggle
        className={cn(triggerClassName, showUsername && "w-auto justify-start")}
        contentClassName={
          showUsername
            ? "h-auto w-auto min-w-0 justify-start gap-1 px-1"
            : undefined
        }
        fullWidth={!showUsername}
      >
        <div className="flex min-w-0 items-center gap-2">
          <div
            className="h-6 w-6 shrink-0 rounded-lg focus-visible:outline-0"
            data-testid="user-profile-settings"
          >
            <CustomProfileIcon />
          </div>
          {showUsername ? (
            <span className="min-w-0 truncate text-sm font-medium">
              {username || "Guest"}
            </span>
          ) : null}
        </div>
      </HeaderMenuToggle>
      <HeaderMenuItems position={menuPosition} classNameSize="w-[272px]">
        <div className="divide-y divide-foreground/10">
          <div>
            <div className="h-[44px] items-center px-4 pt-3">
              <div className="flex items-center justify-between">
                <span
                  data-testid="menu_version_button"
                  id="menu_version_button"
                  className="text-sm"
                >
                  {t("account.version")}
                </span>
                <div
                  className={cn(
                    "float-right text-xs",
                    isLatestVersion && "text-accent-emerald-foreground",
                    !isLatestVersion && "text-accent-amber-foreground",
                  )}
                >
                  {version || "—"}
                  {hasVersionDetails ? (
                    <>
                      {" "}
                      {isLatestVersion
                        ? t("account.latest")
                        : t("account.updateAvailable")}
                    </>
                  ) : null}
                </div>
              </div>
            </div>
          </div>

          <div>
            <HeaderMenuItemButton
              onClick={() => {
                navigate("/settings");
              }}
            >
              <span
                data-testid="menu_settings_button"
                id="menu_settings_button"
              >
                {t("account.settings")}
              </span>
            </HeaderMenuItemButton>

            {isAdmin && !autoLogin && (
              <div>
                <HeaderMenuItemButton
                  onClick={() => {
                    navigate("/admin");
                  }}
                >
                  <span
                    data-testid="menu_admin_page_button"
                    id="menu_admin_page_button"
                  >
                    {t("account.adminPage")}
                  </span>
                </HeaderMenuItemButton>
              </div>
            )}

            {canShowGroupPage && (
              <HeaderMenuItemButton
                onClick={() => {
                  navigate("/groups");
                }}
              >
                <span
                  data-testid="menu_group_page_button"
                  id="menu_group_page_button"
                >
                  {t("account.groupPage")}
                </span>
              </HeaderMenuItemButton>
            )}

            <HeaderMenuItemLink
              newPage
              href={ENABLE_DATASTAX_LANGFLOW ? DATASTAX_DOCS_URL : DOCS_URL}
            >
              <span data-testid="menu_docs_button" id="menu_docs_button">
                {t("account.docs")}
              </span>
            </HeaderMenuItemLink>
          </div>

          {/* <div>
            <HeaderMenuItemLink newPage href={GITHUB_URL}>
              <span
                data-testid="menu_github_button"
                id="menu_github_button"
                className="flex items-center gap-2"
              >
                <FaGithub className="h-4 w-4" />
                {t("account.github")}
              </span>
            </HeaderMenuItemLink>
            <HeaderMenuItemLink newPage href={DISCORD_URL}>
              <span
                data-testid="menu_discord_button"
                id="menu_discord_button"
                className="flex items-center gap-2"
              >
                <FaDiscord className="h-4 w-4 text-[#5865F2]" />
                {t("account.discord")}
              </span>
            </HeaderMenuItemLink>
            <HeaderMenuItemLink newPage href={TWITTER_URL}>
              <span
                data-testid="menu_twitter_button"
                id="menu_twitter_button"
                className="flex items-center gap-2"
              >
                <ForwardedIconComponent
                  strokeWidth={2}
                  name="TwitterX"
                  className="h-4 w-4"
                />
                {t("account.twitter")}
              </span>
            </HeaderMenuItemLink>
          </div> */}

          <div className="flex items-center justify-between px-4 py-[6.5px] text-sm">
            <span className="">{t("account.theme")}</span>
            <div className="relative top-[1px] float-right">
              <ThemeButtons />
            </div>
          </div>

          {!autoLogin && !hideLogoutButton && (
            <div>
              <HeaderMenuItemButton onClick={handleLogout} icon="log-out">
                {t("account.logout")}
              </HeaderMenuItemButton>
            </div>
          )}
        </div>
      </HeaderMenuItems>
    </HeaderMenu>
  );
};
