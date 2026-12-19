"use client";

import { Plane } from "lucide-react";

export function FlightSceneFallback({ reason }: { reason: string }) {
  return (
    <div
      data-testid="flight-fallback-scene"
      className="relative flex h-full w-full flex-col items-center justify-center overflow-hidden bg-[radial-gradient(ellipse_at_top,#122d54_0%,#061021_65%,#030812_100%)] p-8 text-center"
    >
      <svg
        viewBox="0 0 600 220"
        className="mb-6 w-full max-w-lg opacity-85"
        aria-hidden
      >
        <defs>
          <linearGradient id="flightArc" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0.1" />
            <stop offset="50%" stopColor="#38bdf8" stopOpacity="0.9" />
            <stop offset="100%" stopColor="#7dd3fc" stopOpacity="0.15" />
          </linearGradient>
        </defs>
        <path
          d="M 40 165 Q 300 25 560 145"
          fill="none"
          stroke="url(#flightArc)"
          strokeWidth="2"
          strokeDasharray="6 6"
        />
        <circle cx="40" cy="165" r="4" fill="#38bdf8" />
        <circle cx="300" cy="82" r="5" fill="#e0f2fe" />
        <circle cx="560" cy="145" r="4" fill="#38bdf8" />
      </svg>
      <div className="inline-flex items-center gap-2 rounded-full border border-sky-400/25 bg-sky-400/10 px-3.5 py-1.5 text-xs font-medium text-sky-200">
        <Plane className="h-3.5 w-3.5" />
        Lightweight 2D Flight Deck
      </div>
      <p className="mt-3 max-w-md text-xs leading-relaxed text-sky-100/70">{reason}</p>
    </div>
  );
}
