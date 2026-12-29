import { useEffect, useRef } from "react";

/** Polls callback every `intervalMs` while enabled and the browser tab is visible. */
export function usePolling(
  callback: () => void | Promise<void>,
  intervalMs: number,
  enabled: boolean
) {
  const cbRef = useRef(callback);
  cbRef.current = callback;

  useEffect(() => {
    if (!enabled) return;
    let timer: number | null = null;

    const tick = () => {
      if (document.visibilityState === "visible") {
        void cbRef.current();
      }
    };

    timer = window.setInterval(tick, intervalMs);
    return () => {
      if (timer !== null) window.clearInterval(timer);
    };
  }, [intervalMs, enabled]);
}
