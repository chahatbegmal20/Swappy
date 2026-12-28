"use client";

import { useCallback, useEffect, useRef, useState } from "react";

/** One clock for the stage, the timeline and the analysis report. */
export function usePlayback(total: number) {
  const [time, setTime] = useState(0);
  const [playing, setPlaying] = useState(false);
  const clock = useRef({ time: 0, last: 0 });

  const seek = useCallback(
    (t: number) => {
      const v = Math.max(0, Math.min(total, t));
      clock.current.time = v;
      setTime(v);
    },
    [total],
  );

  useEffect(() => {
    if (!playing) return;
    clock.current.last = performance.now();
    let frame = 0;
    const tick = (now: number) => {
      const c = clock.current;
      c.time = Math.min(total, c.time + (now - c.last) / 1000);
      c.last = now;
      setTime(c.time);
      if (c.time >= total) {
        setPlaying(false);
        return;
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing, total]);

  const toggle = useCallback(() => {
    if (total <= 0) return;
    if (!playing && clock.current.time >= total - 0.05) seek(0);
    setPlaying((p) => !p);
  }, [playing, seek, total]);

  return { time: Math.min(time, total), playing, seek, toggle, pause: () => setPlaying(false) };
}

export type Playback = ReturnType<typeof usePlayback>;
