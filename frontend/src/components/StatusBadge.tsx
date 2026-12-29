import type { ReactNode } from "react";

type Tone = "orange" | "red" | "green" | "amber" | "slate" | "charcoal";

const STYLES: Record<Tone, string> = {
  orange: "border-[#FF4F17]/30 bg-[#FFF0EB] text-[#C83509]",
  red: "border-[#FF4F17]/35 bg-[#FFF0EB] text-[#C83509]",
  green: "border-[#059669]/30 bg-[#E7F7F0] text-[#046C4E]",
  amber: "border-[#D97706]/35 bg-[#FEF4E2] text-[#9A5204]",
  slate: "border-[#1A1A1C]/15 bg-[#ECE9E2] text-[#45433F]",
  charcoal: "border-[#1A1A1C] bg-[#1A1A1C] text-[#F4F2EE]",
};

export function StatusBadge({
  tone,
  icon,
  children,
}: {
  tone: Tone;
  icon?: ReactNode;
  children: ReactNode;
}) {
  return (
    <span
      className={`inline-flex items-center gap-1 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-[11px] font-semibold tracking-wide ${STYLES[tone]}`}
    >
      {icon}
      {children}
    </span>
  );
}
