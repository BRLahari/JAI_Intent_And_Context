import type React from "react";
import { forwardRef } from "react";

export const MicrosoftExcelIcon = forwardRef<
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
    aria-label="Microsoft Excel"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftExcel-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#15803d" />
        <stop offset="1" stopColor="#86efac" />
      </linearGradient>
      <linearGradient
        id="MicrosoftExcel-shine"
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
      fill="url(#MicrosoftExcel-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftExcel-shine)"
    />
    <path d="M6 7h12v10H6z" fill="rgba(255,255,255,0.9)" />
    <path
      d="M9 10l4 4m0-4l-4 4"
      fill="none"
      stroke="#15803d"
      strokeWidth="1.35"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
));

MicrosoftExcelIcon.displayName = "MicrosoftExcelIcon";
