import type React from "react";
import { forwardRef } from "react";

export const MicrosoftOneNoteIcon = forwardRef<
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
    aria-label="Microsoft OneNote"
    {...props}
  >
    <defs>
      <linearGradient
        id="MicrosoftOneNote-panel"
        x1="5"
        x2="19"
        y1="5"
        y2="19"
        gradientUnits="userSpaceOnUse"
      >
        <stop stopColor="#7e22ce" />
        <stop offset="1" stopColor="#d8b4fe" />
      </linearGradient>
      <linearGradient
        id="MicrosoftOneNote-shine"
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
      fill="url(#MicrosoftOneNote-panel)"
    />
    <path
      d="M6 6.5c2.8-1.4 8.4-1.4 12 0v4.2c-3.5-1.1-8.6-1-12 .2z"
      fill="url(#MicrosoftOneNote-shine)"
    />
    <path d="M7 7h10v10H7z" fill="rgba(255,255,255,0.9)" />
    <path
      d="M10 13V9l4 6V9"
      fill="none"
      stroke="#7e22ce"
      strokeWidth="1.35"
      strokeLinecap="round"
      strokeLinejoin="round"
    />
  </svg>
));

MicrosoftOneNoteIcon.displayName = "MicrosoftOneNoteIcon";
