import { useNavigate } from "react-router-dom";
import { ArrowRight, PlayCircle, X } from "lucide-react";
import { useAppUI } from "./AppUIContext";

const DEMO_STEPS = [
  { label: "1. Shop", to: "/shop", hint: "Order Tomato" },
  { label: "2. Mistake", to: "/control", hint: "Set Tomato ₹140" },
  { label: "3. Rollback", to: "/control", hint: "Restore ₹100" },
  { label: "4. Investigate", to: "/incident", hint: "Ask AI" },
  { label: "5. Audit & Sign", to: "/incident", hint: "Hold to approve" },
  { label: "6. Return", to: "/incident", hint: "Execute → Wallet" },
];

export function DemoModeBar() {
  const { demoMode, setDemoMode } = useAppUI();
  const navigate = useNavigate();

  if (!demoMode) return null;

  return (
    <div className="pointer-events-none fixed inset-x-0 top-[3px] z-[75] flex justify-center px-2 pt-1.5 md:pl-[80px]">
      <div className="card-charcoal pointer-events-auto flex w-full max-w-3xl items-center gap-1.5 rounded-full px-2 py-1.5 shadow-xl">
        <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[#FF4F17] px-2.5 py-1 text-[10px] font-extrabold uppercase tracking-wider text-white">
          <PlayCircle className="h-3 w-3" />
          Demo
        </span>
        <div className="flex min-w-0 flex-1 items-center gap-1.5 overflow-x-auto">
          {DEMO_STEPS.map((step, i) => (
            <button
              key={step.label}
              type="button"
              onClick={() => navigate(step.to)}
              title={step.hint}
              className="inline-flex min-h-[28px] shrink-0 items-center gap-1 rounded-full bg-white/10 px-2.5 py-0.5 text-[11px] font-bold text-white transition hover:bg-[#059669]"
            >
              {step.label}
              {i < DEMO_STEPS.length - 1 && <ArrowRight className="h-2.5 w-2.5 opacity-60" />}
            </button>
          ))}
        </div>
        <button
          type="button"
          aria-label="Close demo mode"
          onClick={() => setDemoMode(false)}
          className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full bg-white/10 text-zinc-200 hover:bg-white/20 hover:text-white"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
    </div>
  );
}
