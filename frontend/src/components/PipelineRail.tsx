import {
  AlertTriangle,
  Check,
  CircleDashed,
  Hand,
  Lock,
  Play,
} from "lucide-react";
import type { PipelineStep } from "../api/client";

export function PipelineRail({
  steps,
  completed = false,
}: {
  steps: PipelineStep[];
  completed?: boolean;
}) {
  const doneCount = steps.filter((s) => s.status === "done" || s.status === "manual").length;
  const pct = Math.min(100, Math.round((doneCount / Math.max(1, steps.length)) * 100));

  return (
    <div className="space-y-2">
      <div className="flex items-center justify-between text-[11px] font-bold uppercase tracking-[0.18em] text-[#5A5854]">
        <span>Money Trail · 8 Steps</span>
        <span className="sm:hidden">Swipe →</span>
      </div>
      <nav aria-label="Money Trail 8 steps" className="overflow-x-auto pb-2">
        <div className="relative min-w-[780px] pt-3">
          {/* Glowing Money Trail wire connecting all 8 nodes */}
          <div
            aria-hidden="true"
            className="absolute left-8 right-8 top-[30px] h-[3px] rounded-full bg-[#1A1A1C]/12"
          />
          <div
            aria-hidden="true"
            className={`absolute left-8 top-[30px] h-[3px] rounded-full transition-all duration-500 ${
              completed
                ? "trail-line-emerald trail-glow-emerald"
                : "trail-line-orange trail-glow-orange"
            }`}
            style={{ width: `calc(${pct}% - 2rem)` }}
          />

          <ol className="relative grid grid-cols-8 gap-2">
            {steps.map((s) => {
              const isDone = s.status === "done";
              const isReady = s.status === "ready";
              const isWarn = s.status === "manual" || s.status === "review";

              const nodeClass = isDone
                ? completed
                  ? "bg-[#059669] text-white ring-4 ring-[#E7F7F0]"
                  : "bg-[#1A1A1C] text-white ring-4 ring-[#ECE9E2]"
                : isWarn
                ? "bg-[#D97706] text-white ring-4 ring-[#FEF4E2]"
                : isReady
                ? "bg-[#FF4F17] text-white ring-4 ring-[#FFF0EB] trail-glow-orange"
                : "bg-[#FBFAF8] text-[#8E8A82] border border-[#1A1A1C]/15";

              return (
                <li key={s.key} className="flex flex-col items-center text-center">
                  <span
                    className={`flex h-9 w-9 items-center justify-center rounded-full transition ${nodeClass}`}
                  >
                    {isDone && <Check className="h-4 w-4 stroke-[3]" />}
                    {s.status === "manual" && <Hand className="h-4 w-4" />}
                    {s.status === "review" && <AlertTriangle className="h-4 w-4" />}
                    {isReady && <Play className="h-3.5 w-3.5 fill-current" />}
                    {s.status === "locked" && <Lock className="h-3.5 w-3.5" />}
                    {s.status === "not_built" && <CircleDashed className="h-3.5 w-3.5" />}
                  </span>
                  <span className="mt-2.5 text-xs font-bold text-[#1A1A1C]">
                    {s.label}
                  </span>
                  <span
                    className={`mt-0.5 text-[10px] font-semibold ${
                      isWarn
                        ? "text-[#9A5204]"
                        : isReady
                        ? "text-[#C83509]"
                        : isDone && completed
                        ? "text-[#046C4E]"
                        : "text-[#5A5854]"
                    }`}
                  >
                    {s.note}
                  </span>
                </li>
              );
            })}
          </ol>
        </div>
      </nav>
    </div>
  );
}
