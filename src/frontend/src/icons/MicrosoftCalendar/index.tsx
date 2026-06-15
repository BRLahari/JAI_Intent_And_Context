import type React from "react";
import { forwardRef } from "react";

export const MicrosoftCalendarIcon = forwardRef<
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
    aria-label="Microsoft Calendar"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftCalendar-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#2563eb" />
        <stop offset="1" stopColor="#60a5fa" />
      </linearGradient>
      <linearGradient
        id="MicrosoftCalendar-shine"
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
      fill="url(#MicrosoftCalendar-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftCalendar-shine)"
    />
    <path d="M6 8h12v10H6z" fill="rgba(255,255,255,0.9)" />
    <path
      d="M8 12h2v2H8zm4 0h2v2h-2z"
      fill="none"
      stroke="#2563eb"
      strokeWidth="1.35"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
));

MicrosoftCalendarIcon.displayName = "MicrosoftCalendarIcon";
