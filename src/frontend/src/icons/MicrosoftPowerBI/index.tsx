import type React from "react";
import { forwardRef } from "react";

export const MicrosoftPowerBIIcon = forwardRef<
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
    aria-label="Microsoft PowerBI"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftPowerBI-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#ca8a04" />
        <stop offset="1" stopColor="#fde047" />
      </linearGradient>
      <linearGradient
        id="MicrosoftPowerBI-shine"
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
      fill="url(#MicrosoftPowerBI-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftPowerBI-shine)"
    />
    <path
      d="M6 16h3v-5H6zm5 0h3V8h-3zm5 0h3v-8h-3z"
      fill="rgba(255,255,255,0.9)"
    />
  </svg>
));

MicrosoftPowerBIIcon.displayName = "MicrosoftPowerBIIcon";
