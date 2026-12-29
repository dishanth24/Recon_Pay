import { useEffect, useState } from "react";
import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Coin3D } from "./TrailScenes";

export function CoinBurst({ triggerKey }: { triggerKey: number }) {
  const reduced = useReducedMotion();
  const [active, setActive] = useState(false);

  useEffect(() => {
    if (triggerKey === 0 || reduced) return;
    setActive(true);
    const t = window.setTimeout(() => setActive(false), 1400);
    return () => window.clearTimeout(t);
  }, [triggerKey, reduced]);

  const coins = [
    { x0: -60, y0: -20, x1: -260, y1: 180, delay: 0 },
    { x0: -20, y0: -30, x1: -120, y1: 230, delay: 0.06 },
    { x0: 10, y0: -25, x1: 20, y1: 210, delay: 0.1 },
    { x0: 40, y0: -20, x1: 170, y1: 195, delay: 0.14 },
    { x0: 65, y0: -10, x1: 280, y1: 170, delay: 0.18 },
    { x0: -35, y0: 0, x1: -190, y1: 260, delay: 0.22 },
    { x0: 35, y0: 5, x1: 110, y1: 265, delay: 0.26 },
  ];

  return (
    <div
      aria-hidden="true"
      className="pointer-events-none fixed inset-0 z-[80] flex items-start justify-center overflow-hidden pt-44"
    >
      <AnimatePresence>
        {active &&
          coins.map((c, i) => (
            <motion.div
              key={`${triggerKey}-${i}`}
              initial={{ opacity: 0, x: c.x0, y: c.y0, scale: 0.6, rotate: -20 }}
              animate={{
                opacity: [0, 1, 1, 0],
                x: [c.x0, (c.x0 + c.x1) / 2, c.x1],
                y: [c.y0, c.y0 - 70, c.y1],
                scale: [0.6, 1.15, 0.85],
                rotate: [0, 180, 340],
              }}
              transition={{ duration: 1.05, delay: c.delay, ease: "easeOut" }}
              className="absolute"
            >
              <Coin3D tone="emerald" size={40} />
            </motion.div>
          ))}
      </AnimatePresence>
    </div>
  );
}
