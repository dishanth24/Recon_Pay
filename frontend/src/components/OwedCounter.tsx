import { useEffect, useRef, useState } from "react";
import { useReducedMotion } from "framer-motion";
import { AlertTriangle, CheckCircle2, Flame } from "lucide-react";
import { formatINR } from "../utils/format";

export function OwedCounter({
  stillOwedPaise,
  affectedCount,
  reviewCount,
  hasPlan,
  completed,
  paidPaise = 0,
  correctPaise = 0,
  previousRefundedPaise = 0,
  owedPlanPaise = 0,
}: {
  stillOwedPaise: number;
  affectedCount: number;
  reviewCount: number;
  hasPlan: boolean;
  completed?: boolean;
  paidPaise?: number;
  correctPaise?: number;
  previousRefundedPaise?: number;
  owedPlanPaise?: number;
}) {
  const reduced = useReducedMotion();
  const targetPaise = completed ? owedPlanPaise : stillOwedPaise;
  const [displayPaise, setDisplayPaise] = useState(targetPaise);
  const prevRef = useRef(targetPaise);

  useEffect(() => {
    if (reduced) {
      setDisplayPaise(targetPaise);
      prevRef.current = targetPaise;
      return;
    }
    const start = prevRef.current;
    const end = targetPaise;
    prevRef.current = targetPaise;
    if (start === end) {
      setDisplayPaise(end);
      return;
    }
    const duration = 700;
    const t0 = performance.now();
    let raf = 0;
    const frame = (now: number) => {
      const p = Math.min(1, (now - t0) / duration);
      const eased = 1 - Math.pow(1 - p, 3);
      setDisplayPaise(Math.round(start + (end - start) * eased));
      if (p < 1) raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [targetPaise, reduced]);

  const tone = !hasPlan
    ? "neutral"
    : reviewCount > 0
    ? "review"
    : stillOwedPaise > 0
    ? "owed"
    : "clear";

  const trailClass =
    tone === "clear"
      ? "trail-line-emerald trail-glow-emerald"
      : tone === "owed"
      ? "trail-line-orange trail-glow-orange"
      : "bg-zinc-600";

  return (
    <section
      aria-live="polite"
      className="card-charcoal relative overflow-hidden rounded-[2rem] px-6 py-8 text-center sm:px-10 sm:py-10"
    >
      <div
        aria-hidden="true"
        className={`absolute inset-x-0 bottom-0 h-1 ${trailClass}`}
      />
      <p className="text-[11px] font-bold uppercase tracking-[0.24em] text-zinc-400">
        {completed ? "Returned to customers" : "Still owed to customers"}
      </p>
      <div
        className={`mt-2 font-mono text-5xl font-extrabold tracking-tight tabular-nums sm:text-7xl lg:text-8xl ${
          tone === "owed"
            ? "text-[#FF6A3D]"
            : tone === "review"
            ? "text-[#FBBF24]"
            : tone === "clear"
            ? "text-[#34D399]"
            : "text-zinc-300"
        }`}
      >
        {hasPlan ? formatINR(displayPaise) : "—"}
      </div>

      {/* Live equation from real DB totals */}
      {hasPlan && (
        <p className="mt-4 flex flex-wrap items-center justify-center gap-x-2 gap-y-1 font-mono text-xs text-zinc-300 sm:text-sm">
          <span>
            Paid <strong className="text-white">{formatINR(paidPaise)}</strong>
          </span>
          <span className="text-zinc-500">−</span>
          <span>
            Correct <strong className="text-white">{formatINR(correctPaise)}</strong>
          </span>
          <span className="text-zinc-500">−</span>
          <span>
            Refunded{" "}
            <strong className="text-[#FBBF24]">{formatINR(previousRefundedPaise)}</strong>
          </span>
          <span className="text-zinc-500">=</span>
          <span>
            {completed ? "Returned" : "Owed"}{" "}
            <strong className={completed ? "text-[#34D399]" : owedPlanPaise > 0 ? "text-[#FF6A3D]" : "text-[#34D399]"}>
              {formatINR(owedPlanPaise)}
            </strong>
          </span>
        </p>
      )}

      <div className="mt-5 flex justify-center">
        {!hasPlan && (
          <span className="rounded-full bg-white/10 px-3.5 py-1 text-xs font-semibold text-zinc-300">
            Trace & Calculate next
          </span>
        )}
        {hasPlan && tone === "owed" && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#FF4F17]/20 px-3.5 py-1 text-xs font-bold text-[#FF9B7B]">
            <Flame className="h-3.5 w-3.5" />
            {affectedCount} affected
          </span>
        )}
        {hasPlan && tone === "review" && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#D97706]/25 px-3.5 py-1 text-xs font-bold text-[#FCD34D]">
            <AlertTriangle className="h-3.5 w-3.5" />
            {reviewCount} in review
          </span>
        )}
        {hasPlan && tone === "clear" && (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-[#059669]/25 px-3.5 py-1 text-xs font-bold text-[#6EE7B7]">
            <CheckCircle2 className="h-3.5 w-3.5" />
            {completed ? `${formatINR(owedPlanPaise)} returned` : "₹0 owed"}
          </span>
        )}
      </div>
    </section>
  );
}
