"use client";

import { useEffect, useState } from "react";

export type QualityTier = "high" | "medium" | "low";

export interface FlightCapabilities {
  webglSupported: boolean;
  reducedMotion: boolean;
  qualityTier: QualityTier;
  tabVisible: boolean;
  isMobile: boolean;
}

function detectWebGL(): boolean {
  if (typeof window === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl")),
    );
  } catch {
    return false;
  }
}

function detectQualityTier(): { tier: QualityTier; isMobile: boolean } {
  if (typeof window === "undefined") return { tier: "medium", isMobile: false };
  const isMobile = window.innerWidth < 768;
  const cores = navigator.hardwareConcurrency ?? 4;
  const mem = (navigator as Navigator & { deviceMemory?: number }).deviceMemory ?? 4;
  if (isMobile || cores <= 2 || mem <= 2) {
    return { tier: "low", isMobile };
  }
  if (window.innerWidth >= 1024 && cores >= 4 && mem >= 4) {
    return { tier: "high", isMobile: false };
  }
  return { tier: "medium", isMobile: false };
}

export function useFlightCapabilities(): FlightCapabilities {
  const [caps, setCaps] = useState<FlightCapabilities>({
    webglSupported: true,
    reducedMotion: false,
    qualityTier: "medium",
    tabVisible: true,
    isMobile: false,
  });

  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => {
      const { tier, isMobile } = detectQualityTier();
      setCaps({
        webglSupported: detectWebGL(),
        reducedMotion: media.matches,
        qualityTier: tier,
        tabVisible: document.visibilityState === "visible",
        isMobile,
      });
    };

    update();
    media.addEventListener("change", update);
    document.addEventListener("visibilitychange", update);
    window.addEventListener("resize", update);
    return () => {
      media.removeEventListener("change", update);
      document.removeEventListener("visibilitychange", update);
      window.removeEventListener("resize", update);
    };
  }, []);

  return caps;
}
