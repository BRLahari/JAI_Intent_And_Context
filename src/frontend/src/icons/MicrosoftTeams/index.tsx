import type React from "react";
import { forwardRef } from "react";

export const MicrosoftTeamsIcon = forwardRef<
  SVGSVGElement,
  React.SVGProps<SVGSVGElement>
>((props, ref) => (
  <svg
    ref={ref}
    xmlns="http://www.w3.org/2000/svg"
    width="1em"
    height="1em"
    viewBox="0 0 24 24"
    role="img"
    aria-label="Microsoft Teams"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftTeams-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#4f46e5" />
        <stop offset="1" stopColor="#a78bfa" />
      </linearGradient>
      <linearGradient
        id="MicrosoftTeams-shine"
        x1="7"
        x2="17"
        y1="6"
        y2="18"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="white" stopOpacity="0.55" />
        <stop offset="1" stopColor="white" stopOpacity="0" />
      </linearGradient>
    </defs>
    <rect
      x="4"
      y="4"
      width="16"
      height="16"
      rx="4"
      fill="url(#MicrosoftTeams-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftTeams-shine)"
    />
    <path d="M7 8h7v8H7z" fill="rgba(255,255,255,0.9)" />
    <path
      d="M15 10h3v5h-3z"
      fill="none"
      stroke="#4f46e5"
      strokeWidth="1.35"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
));

MicrosoftTeamsIcon.displayName = "MicrosoftTeamsIcon";
