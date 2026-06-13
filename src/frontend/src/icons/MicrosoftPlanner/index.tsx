import type React from "react";
import { forwardRef } from "react";

export const MicrosoftPlannerIcon = forwardRef<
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
    aria-label="Microsoft Planner"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftPlanner-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#0f766e" />
        <stop offset="1" stopColor="#5eead4" />
      </linearGradient>
      <linearGradient
        id="MicrosoftPlanner-shine"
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
      fill="url(#MicrosoftPlanner-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftPlanner-shine)"
    />
    <path d="M6 7h12v10H6z" fill="rgba(255,255,255,0.9)" />
    <path
      d="M8 10h3v5H8zm5 0h3v2h-3z"
      fill="none"
      stroke="#0f766e"
      strokeWidth="1.35"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
));

MicrosoftPlannerIcon.displayName = "MicrosoftPlannerIcon";
