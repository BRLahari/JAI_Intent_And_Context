import type React from "react";
import { forwardRef } from "react";

export const MicrosoftFabricIcon = forwardRef<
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
    aria-label="Microsoft Fabric"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftFabric-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#7c3aed" />
        <stop offset="1" stopColor="#67e8f9" />
      </linearGradient>
      <linearGradient
        id="MicrosoftFabric-shine"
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
      fill="url(#MicrosoftFabric-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftFabric-shine)"
    />
    <path d="M12 5l6 3.5v7L12 19l-6-3.5v-7z" fill="rgba(255,255,255,0.9)" />
    <path
      d="M12 5v14M6 8.5l12 7"
      fill="none"
      stroke="#7c3aed"
      strokeWidth="1.35"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
));

MicrosoftFabricIcon.displayName = "MicrosoftFabricIcon";
