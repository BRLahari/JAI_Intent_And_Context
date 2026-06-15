import type React from "react";
import { forwardRef } from "react";

export const MicrosoftOneDriveIcon = forwardRef<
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
    aria-label="Microsoft OneDrive"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftOneDrive-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#0369a1" />
        <stop offset="1" stopColor="#93c5fd" />
      </linearGradient>
      <linearGradient
        id="MicrosoftOneDrive-shine"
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
      fill="url(#MicrosoftOneDrive-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftOneDrive-shine)"
    />
    <path
      d="M7 15h10a3 3 0 0 0-1-5.8 4.5 4.5 0 0 0-8.4 1.2A2.8 2.8 0 0 0 7 15z"
      fill="rgba(255,255,255,0.9)"
    />
  </svg>
));

MicrosoftOneDriveIcon.displayName = "MicrosoftOneDriveIcon";
