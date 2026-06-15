import type React from "react";
import { forwardRef } from "react";

export const MicrosoftDataverseIcon = forwardRef<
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
    aria-label="Microsoft Dataverse"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftDataverse-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#4338ca" />
        <stop offset="1" stopColor="#c4b5fd" />
      </linearGradient>
      <linearGradient
        id="MicrosoftDataverse-shine"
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
      fill="url(#MicrosoftDataverse-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftDataverse-shine)"
    />
    <path
      d="M12 6c3.3 0 6 1 6 2.3v7.4c0 1.3-2.7 2.3-6 2.3s-6-1-6-2.3V8.3C6 7 8.7 6 12 6z"
      fill="rgba(255,255,255,0.9)"
    />
    <path
      d="M6 8.5c0 1.3 2.7 2.3 6 2.3s6-1 6-2.3"
      fill="none"
      stroke="#4338ca"
      strokeWidth="1.35"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
));

MicrosoftDataverseIcon.displayName = "MicrosoftDataverseIcon";
