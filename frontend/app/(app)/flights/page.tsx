"use client";

import dynamic from "next/dynamic";
import { Plane } from "lucide-react";
import { useFlightCapabilities } from "@/components/flights/capabilities";
import { FlightSceneFallback } from "@/components/flights/flight-fallback";

const FlightScene = dynamic(() => import("@/components/flights/flight-scene"), {
  ssr: false,
  loading: () => (
    <div
      data-testid="flight-3d-loading"
      className="flex h-full w-full flex-col items-center justify-center bg-[#0b2244] text-sky-100"
    >
      <Plane className="h-7 w-7 animate-pulse text-sky-300" />
    </div>
  ),
});

export default function FlightsPage() {
  const caps = useFlightCapabilities();

  return (
    <section
      aria-label="Flight Mode Coming Soon"
      className="relative h-[calc(100vh-5.5rem)] min-h-[540px] w-full overflow-hidden rounded-3xl border border-sky-200/15 bg-[#0b2244] shadow-[0_32px_90px_-40px_rgba(4,14,32,0.85)]"
    >
      {caps.webglSupported ? (
        <FlightScene
          qualityTier={caps.qualityTier}
          reducedMotion={caps.reducedMotion}
          tabVisible={caps.tabVisible}
        />
      ) : (
        <FlightSceneFallback reason="WebGL is unavailable in this browser; displaying the lightweight 2D flight deck." />
      )}

      {/* Subtle atmospheric bottom gradient so text stays crisp without obscuring the aircraft */}
      <div
        className="pointer-events-none absolute inset-x-0 bottom-0 h-64 bg-gradient-to-t from-[#040d1d]/85 via-[#040d1d]/35 to-transparent"
        aria-hidden
      />

      {/* Minimal Coming Soon messaging */}
      <div className="pointer-events-none absolute inset-x-0 bottom-0 flex flex-col justify-end p-6 sm:p-10">
        <div className="max-w-xl">
          <p className="font-mono text-[11px] font-semibold uppercase tracking-[0.26em] text-sky-300">
            FLIGHT MODE
          </p>
          <h1 className="mt-2.5 text-balance text-3xl font-semibold tracking-[-0.03em] text-white sm:text-5xl">
            Something new is taking off.
          </h1>
          <p className="mt-3 text-sm leading-relaxed text-sky-100/85 sm:text-base">
            An exciting new way to monitor your flight connections is coming to Fog Mode.
          </p>
          <div className="mt-5 flex flex-wrap items-center gap-2.5">
            <span className="inline-flex items-center gap-2 rounded-full border border-sky-300/30 bg-[#06152c]/70 px-3.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-sky-200 backdrop-blur-md">
              <span
                className={
                  caps.reducedMotion
                    ? "h-1.5 w-1.5 rounded-full bg-sky-300"
                    : "h-1.5 w-1.5 animate-pulse rounded-full bg-sky-300"
                }
              />
              WORK IN PROGRESS
            </span>
            <span className="rounded-full border border-white/20 bg-white/10 px-3.5 py-1 font-mono text-[10px] font-semibold uppercase tracking-[0.18em] text-white backdrop-blur-md">
              COMING SOON
            </span>
          </div>
        </div>
      </div>
    </section>
  );
}
