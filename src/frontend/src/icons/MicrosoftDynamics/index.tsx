import type React from "react";
import { forwardRef } from "react";

export const MicrosoftDynamicsIcon = forwardRef<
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
    aria-label="Microsoft Dynamics"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftDynamics-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#1d4ed8" />
        <stop offset="1" stopColor="#818cf8" />
      </linearGradient>
      <linearGradient
        id="MicrosoftDynamics-shine"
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
      fill="url(#MicrosoftDynamics-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftDynamics-shine)"
    />
    <path d="M8 6l8 4-5 2 5 2-8 4z" fill="rgba(255,255,255,0.9)" />
  </svg>
));

MicrosoftDynamicsIcon.displayName = "MicrosoftDynamicsIcon";
