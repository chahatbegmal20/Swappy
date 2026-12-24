"use client";

import dynamic from "next/dynamic";
import { useEffect, useRef, useState } from "react";
import { HeroSculptureFallback } from "@/components/three/hero-sculpture-fallback";

const HeroSculpture = dynamic(
  () =>
    import("@/components/three/hero-sculpture").then((m) => m.HeroSculpture),
  {
    ssr: false,
    loading: () => <HeroSculptureFallback className="h-full w-full" />,
  },
);

function canUseWebGL() {
  try {
    const canvas = document.createElement("canvas");
    return !!(canvas.getContext("webgl2") || canvas.getContext("webgl"));
  } catch {
    return false;
  }
}

/**
 * Paint the CSS sculpture immediately, then swap in the 3D form
 * as soon as the first WebGL frame is ready.
 */
export function HeroCanvas() {
  const hostRef = useRef<HTMLDivElement>(null);
  const [useWebGL, setUseWebGL] = useState(false);
  const [webglReady, setWebglReady] = useState(false);

  useEffect(() => {
    const motionQuery = window.matchMedia("(prefers-reduced-motion: reduce)");
    const narrow = window.matchMedia("(max-width: 900px)");
    const saveData =
      (navigator as Navigator & { connection?: { saveData?: boolean } })
        .connection?.saveData === true;

    if (motionQuery.matches || narrow.matches || saveData) {
      return;
    }

    if (!canUseWebGL()) return;

    const frame = window.requestAnimationFrame(() => {
      setUseWebGL(true);
    });
    return () => window.cancelAnimationFrame(frame);
  }, []);

  return (
    <div ref={hostRef} className="relative h-full min-h-[100svh] w-full">
      <HeroSculptureFallback
        className={`h-full w-full transition-opacity duration-300 ${
          webglReady ? "opacity-0" : "opacity-100"
        }`}
      />
      {useWebGL ? (
        <div
          className={`absolute inset-0 transition-opacity duration-300 ${
            webglReady ? "opacity-100" : "opacity-0"
          }`}
        >
          <HeroSculpture
            className="h-full w-full"
            onReady={() => setWebglReady(true)}
          />
        </div>
      ) : null}
    </div>
  );
}
