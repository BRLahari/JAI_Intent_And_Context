import type { AriaAttributes, CSSProperties, ReactNode } from "react";
import type { WorkspaceTheme } from "../theme";

type PillProps = {
  children: ReactNode;
  theme: WorkspaceTheme;
  style?: CSSProperties;
  className?: string;
  ariaLabel?: string;
  ariaCurrent?: AriaAttributes["aria-current"];
  title?: string;
};

export function TopBarPill({
  children,
  theme,
  style,
  className,
  ariaLabel,
  ariaCurrent,
  title,
}: PillProps) {
  return (
    <span
      aria-label={ariaLabel}
      aria-current={ariaCurrent}
      title={title}
      className={`inline-flex h-6 shrink-0 items-center whitespace-nowrap rounded-md px-2 text-[11px] ${className ?? ""}`}
      style={{
        border: `1px solid ${theme.pillBorder}`,
        color: theme.textSecondary,
        backgroundColor: theme.pillBg,
        ...style,
      }}
    >
      {children}
    </span>
  );
}

export function TopBarDivider({ theme }: { theme: WorkspaceTheme }) {
  return (
    <span
      className="mx-1 h-5 w-px shrink-0"
      style={{ backgroundColor: theme.panelBorder }}
      aria-hidden="true"
      data-testid="topbar-divider"
    />
  );
}

export function StatusDot({ color }: { color: string }) {
  return (
    <span
      className="mr-1.5 inline-block size-[7px] rounded-full"
      style={{ backgroundColor: color }}
      aria-hidden="true"
    />
  );
}

export function IconLock({
  theme,
  className = "",
}: {
  theme: WorkspaceTheme;
  className?: string;
}) {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      data-testid="icon-lock"
      className={`h-3.5 w-3.5 shrink-0 ${className}`}
      style={{ color: theme.textSecondary }}
    >
      <path d="M8 11V7a4 4 0 1 1 8 0v4" />
      <rect x="5" y="11" width="14" height="9" rx="2" />
      <path d="M12 15v2" />
    </svg>
  );
}

export function IconStopOutline({ theme }: { theme: WorkspaceTheme }) {
  return (
    <span
      className="inline-block h-[10px] w-[10px] border"
      style={{ borderColor: theme.error }}
      aria-hidden="true"
      data-testid="icon-stop-outline"
    />
  );
}

export function IconButton({
  label,
  onClick,
  children,
  theme,
  style,
  disabled = false,
  ariaBusy,
}: {
  label: string;
  onClick: () => void;
  children: ReactNode;
  theme: WorkspaceTheme;
  style?: CSSProperties;
  disabled?: boolean;
  ariaBusy?: AriaAttributes["aria-busy"];
}) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      disabled={disabled}
      aria-busy={ariaBusy}
      className="inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-md border text-[12px] disabled:cursor-not-allowed disabled:opacity-50"
      style={{
        borderColor: theme.pillBorder,
        backgroundColor: theme.pillBg,
        color: theme.textSecondary,
        ...style,
      }}
    >
      {children}
    </button>
  );
}

export function IconBell({
  theme,
  className = "",
}: {
  theme: WorkspaceTheme;
  className?: string;
}) {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      data-testid="icon-bell"
      className={`h-3.5 w-3.5 shrink-0 ${className}`}
      style={{ color: theme.textSecondary }}
    >
      <path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2H4.5L6 16Z" />
      <path d="M10 20a2 2 0 0 0 4 0" />
    </svg>
  );
}

export function IconShield({
  theme,
  className = "",
}: {
  theme: WorkspaceTheme;
  className?: string;
}) {
  return (
    <svg
      width="11"
      height="11"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.6}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      data-testid="icon-shield"
      className={`mr-1.5 h-[11px] w-[11px] shrink-0 ${className}`}
      style={{ color: theme.warning }}
    >
      <path d="M12 3 4 6v6c0 5 3.5 8.5 8 9 4.5-.5 8-4 8-9V6l-8-3Z" />
    </svg>
  );
}
