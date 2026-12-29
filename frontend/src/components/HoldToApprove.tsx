import { useEffect, useRef, useState } from "react";
import { useReducedMotion } from "framer-motion";
import { Loader2, ShieldCheck } from "lucide-react";
import { formatINR } from "../utils/format";

const HOLD_MS = 1200;

export function HoldToApprove({
  amountPaise,
  planHash,
  disabled,
  busy,
  onConfirm,
}: {
  amountPaise: number;
  planHash: string;
  disabled: boolean;
  busy: boolean;
  onConfirm: () => void;
}) {
  const reduced = useReducedMotion();
  const [progress, setProgress] = useState(0);
  const [holding, setHolding] = useState(false);
  const rafRef = useRef<number | null>(null);
  const startRef = useRef<number>(0);
  const firedRef = useRef(false);

  const cancelHold = () => {
    setHolding(false);
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    if (!firedRef.current) setProgress(0);
  };

  useEffect(() => {
    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
    };
  }, []);

  const startHold = () => {
    if (disabled || busy) return;
    if (reduced) {
      firedRef.current = true;
      setProgress(1);
      onConfirm();
      return;
    }
    firedRef.current = false;
    setHolding(true);
    startRef.current = performance.now();
    const tick = (now: number) => {
      const p = Math.min(1, (now - startRef.current) / HOLD_MS);
      setProgress(p);
      if (p >= 1) {
        firedRef.current = true;
        setHolding(false);
        rafRef.current = null;
        onConfirm();
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  };

  return (
    <div className="space-y-2">
      <button
        type="button"
        disabled={disabled || busy}
        onPointerDown={startHold}
        onPointerUp={cancelHold}
        onPointerLeave={cancelHold}
        onPointerCancel={cancelHold}
        onKeyDown={(e) => {
          if ((e.key === " " || e.key === "Enter") && !holding && !e.repeat) {
            e.preventDefault();
            startHold();
          }
        }}
        onKeyUp={(e) => {
          if (e.key === " " || e.key === "Enter") cancelHold();
        }}
        className="relative w-full select-none overflow-hidden rounded-2xl bg-[#1A1A1C] px-5 py-4 text-left font-bold text-white shadow-lg transition hover:bg-[#27272A] disabled:cursor-not-allowed disabled:opacity-40"
      >
        <span
          aria-hidden="true"
          className="absolute inset-y-0 left-0 bg-gradient-to-r from-[#FF4F17] to-[#059669]"
          style={{ width: `${Math.round(progress * 100)}%` }}
        />
        <span className="relative z-10 flex flex-col items-start justify-between gap-1 sm:flex-row sm:items-center">
          <span className="inline-flex items-center gap-2 text-sm sm:text-base">
            {busy ? (
              <Loader2 className="h-5 w-5 animate-spin" />
            ) : (
              <ShieldCheck className="h-5 w-5 text-[#FF8559]" />
            )}
            {busy
              ? "Approving..."
              : holding
              ? "Keep holding..."
              : reduced
              ? `Approve ${formatINR(amountPaise)}`
              : `Hold to approve ${formatINR(amountPaise)}`}
          </span>
          <span className="font-mono text-[11px] font-medium text-zinc-300">
            #{planHash.slice(0, 8)}
          </span>
        </span>
      </button>
      <p className="text-[11px] font-medium text-[#5A5854]">
        {reduced ? "Click to sign." : "Hold 1.2s to sign."} Execute runs separately.
      </p>
    </div>
  );
}
