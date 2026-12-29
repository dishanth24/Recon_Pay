import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, Clock, Flame, X } from "lucide-react";
import type { PlanLineRecord } from "../api/client";
import { formatDateTime, formatINR, formatQty } from "../utils/format";
import { StatusBadge } from "./StatusBadge";

export function WhyDrawer({
  line,
  onClose,
}: {
  line: PlanLineRecord | null;
  onClose: () => void;
}) {
  return (
    <AnimatePresence>
      {line && (
        <div
          className="fixed inset-0 z-50 flex justify-end"
          role="dialog"
          aria-modal="true"
          aria-label="Calculation breakdown"
        >
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
            onClick={onClose}
            className="absolute inset-0 bg-[#1A1A1C]/45 backdrop-blur-sm"
          />
          <motion.aside
            initial={{ x: "100%" }}
            animate={{ x: 0 }}
            exit={{ x: "100%" }}
            transition={{ type: "spring", damping: 30, stiffness: 320 }}
            className="relative z-10 flex h-full w-full max-w-md flex-col border-l border-[#1A1A1C]/10 bg-[#FBFAF8] shadow-2xl"
          >
            <header className="flex items-start justify-between gap-3 border-b border-[#1A1A1C]/10 px-5 py-4">
              <div>
                <p className="text-[11px] font-bold uppercase tracking-[0.18em] text-[#5A5854]">
                  Why this amount
                </p>
                <h2 className="mt-0.5 font-mono text-lg font-extrabold text-[#1A1A1C]">
                  {line.order_number}
                </h2>
                <p className="text-xs text-[#5A5854]">{line.customer_display_name}</p>
              </div>
              <button
                type="button"
                onClick={onClose}
                aria-label="Close"
                className="rounded-xl border border-[#1A1A1C]/15 p-2 text-[#5A5854] hover:bg-[#ECE9E2] hover:text-[#1A1A1C]"
              >
                <X className="h-4 w-4" />
              </button>
            </header>

            <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5">
              <div className="card-charcoal rounded-2xl p-5">
                <div className="flex flex-wrap items-center gap-2">
                  {line.disposition === "affected" && (
                    <StatusBadge tone="orange" icon={<Flame className="h-3 w-3" />}>
                      Overcharged
                    </StatusBadge>
                  )}
                  {line.disposition === "review" && (
                    <StatusBadge tone="amber" icon={<AlertTriangle className="h-3 w-3" />}>
                      Review
                    </StatusBadge>
                  )}
                  {line.disposition === "excluded" && (
                    <StatusBadge tone="slate" icon={<CheckCircle2 className="h-3 w-3" />}>
                      Excluded
                    </StatusBadge>
                  )}
                  {line.from_saved_cart && (
                    <StatusBadge tone="amber" icon={<Clock className="h-3 w-3" />}>
                      Saved cart
                    </StatusBadge>
                  )}
                </div>
                <p
                  className={`mt-3 font-mono text-4xl font-extrabold tabular-nums ${
                    line.calculated_refund_paise > 0
                      ? "text-[#FF6A3D]"
                      : line.disposition === "review"
                      ? "text-[#FBBF24]"
                      : "text-zinc-300"
                  }`}
                >
                  {formatINR(line.calculated_refund_paise)}
                </p>
                <p className="mt-1 text-xs text-zinc-300">{line.reason_text}</p>
              </div>

              <section>
                <h3 className="mb-2 text-[11px] font-bold uppercase tracking-[0.18em] text-[#5A5854]">
                  Breakdown
                </h3>
                <div className="divide-y divide-[#1A1A1C]/10 overflow-hidden rounded-2xl border border-[#1A1A1C]/12 bg-white">
                  {line.breakdown.map((step, i) => (
                    <div key={i} className="flex items-start justify-between gap-3 p-3.5">
                      <div>
                        <p className="text-sm font-semibold text-[#1A1A1C]">{step.label}</p>
                        <p className="mt-0.5 text-xs text-[#5A5854]">{step.detail}</p>
                      </div>
                      <span
                        className={`shrink-0 font-mono text-sm font-bold tabular-nums ${
                          step.amount_paise < 0
                            ? "text-[#D97706]"
                            : step.label === "Refund owed" && step.amount_paise > 0
                            ? "text-[#FF4F17]"
                            : "text-[#1A1A1C]"
                        }`}
                      >
                        {step.amount_paise < 0 ? "−" : ""}
                        {formatINR(Math.abs(step.amount_paise))}
                      </span>
                    </div>
                  ))}
                </div>
              </section>

              <section className="space-y-2 rounded-2xl border border-[#1A1A1C]/12 bg-[#ECE9E2]/60 p-4 text-xs text-[#1A1A1C]">
                <div className="flex justify-between">
                  <span className="text-[#5A5854]">Price locked</span>
                  <span className="font-medium">{formatDateTime(line.pricing_snapshot_at)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#5A5854]">Placed</span>
                  <span className="font-medium">{formatDateTime(line.placed_at)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[#5A5854]">Paid</span>
                  <span className="font-mono font-bold">{formatINR(line.paid_paise)}</span>
                </div>
                <div className="border-t border-[#1A1A1C]/10 pt-2">
                  {line.items_summary.map((it, idx) => (
                    <div key={idx} className="flex justify-between py-0.5">
                      <span>
                        {it.name} · {formatQty(it.quantity_milli, it.unit)}
                      </span>
                      <span className="font-mono font-semibold">
                        {formatINR(it.line_subtotal_paise)}
                      </span>
                    </div>
                  ))}
                </div>
              </section>
            </div>
          </motion.aside>
        </div>
      )}
    </AnimatePresence>
  );
}
