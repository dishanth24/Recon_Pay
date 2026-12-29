import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { motion, useReducedMotion, useScroll, useTransform } from "framer-motion";
import { QRCodeSVG } from "qrcode.react";
import { ArrowRight, Moon, ScanLine, Sun } from "lucide-react";
import { useAppUI } from "../components/AppUIContext";
import { BubbleButton } from "../components/BubbleButton";
import {
  Coin3D,
  SceneAudit,
  SceneMistake,
  SceneOrders,
  SceneShop,
  SceneWallet,
} from "../components/TrailScenes";

const STAGES = [
  {
    num: "01",
    label: "Shop",
    title: "Live orders",
    tone: "orange" as const,
    Scene: SceneShop,
  },
  {
    num: "02",
    label: "AI Mistake",
    title: "Wrong tag applied",
    tone: "orange" as const,
    Scene: SceneMistake,
  },
  {
    num: "03",
    label: "Orders",
    title: "Every buyer traced",
    tone: "orange" as const,
    Scene: SceneOrders,
  },
  {
    num: "04",
    label: "Audit",
    title: "Math verified. Human signed.",
    tone: "emerald" as const,
    Scene: SceneAudit,
  },
  {
    num: "05",
    label: "Wallet",
    title: "Exact rupees returned",
    tone: "emerald" as const,
    Scene: SceneWallet,
  },
];

export default function LandingPage() {
  const navigate = useNavigate();
  const reduced = useReducedMotion();
  const { theme, toggleTheme } = useAppUI();
  const trailRef = useRef<HTMLDivElement | null>(null);
  const [pointer, setPointer] = useState({ x: 0, y: 0 });

  const { scrollYProgress } = useScroll({
    target: trailRef,
    offset: ["start 75%", "end 65%"],
  });
  const pathLength = useTransform(scrollYProgress, [0, 1], [0.05, 1]);

  useEffect(() => {
    if (reduced) return;
    const onMove = (e: MouseEvent) => {
      const nx = (e.clientX / window.innerWidth - 0.5) * 2;
      const ny = (e.clientY / window.innerHeight - 0.5) * 2;
      setPointer({ x: nx, y: ny });
    };
    window.addEventListener("mousemove", onMove, { passive: true });
    return () => window.removeEventListener("mousemove", onMove);
  }, [reduced]);

  const shopUrl =
    typeof window !== "undefined" ? `${window.location.origin}/shop` : "/shop";

  return (
    <div className="bg-grid-warm min-h-screen overflow-x-hidden text-[#1A1A1C]">
      {/* Signature glowing top wire */}
      <div aria-hidden="true" className="trail-line-orange trail-glow-orange fixed inset-x-0 top-0 z-50 h-[3px]" />

      {/* Minimal top bar */}
      <header className="mx-auto flex max-w-6xl items-center justify-between px-5 pt-6 sm:px-8">
        <div className="flex items-center gap-2.5">
          <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#1A1A1C] font-display text-sm font-black text-[#FF6A3D]">
            R
          </span>
          <span className="font-display text-base font-extrabold tracking-tight">
            ReconPay
          </span>
        </div>
        <div className="flex items-center gap-2">
          <span className="hidden rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] px-3 py-1 text-[11px] font-bold uppercase tracking-[0.16em] text-[#5A5854] sm:inline-flex">
            The Money Trail
          </span>
          <button
            type="button"
            onClick={toggleTheme}
            aria-label="Toggle dark or light theme"
            className="flex h-9 w-9 items-center justify-center rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] text-[#1A1A1C] transition hover:border-[#FF4F17]"
          >
            {theme === "dark" ? <Sun className="h-4 w-4 text-[#FBBF24]" /> : <Moon className="h-4 w-4" />}
          </button>
        </div>
      </header>

      {/* Hero with mouse-reactive floating 3D coins */}
      <section className="relative mx-auto flex min-h-[78vh] max-w-6xl flex-col items-center justify-center px-5 pb-16 pt-12 text-center sm:px-8">
        {/* Mouse-reactive 3D coins (2 subtle on phone, 4 on desktop) */}
        <motion.div
          aria-hidden="true"
          animate={reduced ? undefined : { x: pointer.x * 26, y: pointer.y * 18, rotate: pointer.x * 10 }}
          transition={{ type: "spring", stiffness: 110, damping: 18 }}
          className="pointer-events-none absolute left-3 top-4 sm:left-4 sm:top-16 lg:left-12"
        >
          <Coin3D tone="orange" size={44} className="sm:h-[68px] sm:w-[68px]" />
        </motion.div>
        <motion.div
          aria-hidden="true"
          animate={reduced ? undefined : { x: pointer.x * -22, y: pointer.y * -16, rotate: pointer.x * -8 }}
          transition={{ type: "spring", stiffness: 90, damping: 16 }}
          className="pointer-events-none absolute right-3 top-6 sm:right-6 sm:top-20 lg:right-14"
        >
          <Coin3D tone="emerald" size={42} className="sm:h-[64px] sm:w-[64px]" />
        </motion.div>
        <motion.div
          aria-hidden="true"
          animate={reduced ? undefined : { x: pointer.x * 16, y: pointer.y * -20 }}
          transition={{ type: "spring", stiffness: 100, damping: 18 }}
          className="pointer-events-none absolute bottom-16 left-12 hidden md:block"
        >
          <Coin3D tone="charcoal" size={50} />
        </motion.div>
        <motion.div
          aria-hidden="true"
          animate={reduced ? undefined : { x: pointer.x * -18, y: pointer.y * 22 }}
          transition={{ type: "spring", stiffness: 95, damping: 17 }}
          className="pointer-events-none absolute bottom-20 right-16 hidden md:block"
        >
          <Coin3D tone="orange" size={46} />
        </motion.div>

        <motion.p
          initial={reduced ? false : { opacity: 0, y: 12 }}
          animate={{ opacity: 1, y: 0 }}
          className="mb-5 inline-flex items-center gap-2 rounded-full border border-[#FF4F17]/30 bg-[#FFF0EB] px-4 py-1.5 text-xs font-bold uppercase tracking-[0.18em] text-[#C83509]"
        >
          <span className="h-2 w-2 rounded-full bg-[#FF4F17]" />
          AI judgement · Code money
        </motion.p>

        <motion.h1
          initial={reduced ? false : { opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.06 }}
          className="font-display max-w-5xl text-[clamp(2rem,7.6vw,6.2rem)] font-black uppercase leading-[0.95] tracking-[-0.035em] text-[#1A1A1C]"
        >
          Every
          <br />
          Overcharge.
          <br />
          <span className="bg-gradient-to-r from-[#FF4F17] to-[#059669] bg-clip-text text-transparent">
            Returned.
          </span>
        </motion.h1>

        {/* Big Enter button + Live QR */}
        <motion.div
          initial={reduced ? false : { opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.14 }}
          className="mt-10 flex flex-col items-center gap-6 sm:flex-row sm:gap-8"
        >
          <BubbleButton
            type="button"
            onClick={() => navigate("/welcome")}
            className="group rounded-full bg-[#1A1A1C] px-10 py-5 font-display text-lg font-black uppercase tracking-wide text-white shadow-[0_18px_40px_-14px_rgba(255,79,23,0.55)] hover:bg-[#FF4F17]"
          >
            Enter
            <ArrowRight className="h-5 w-5 transition-transform group-hover:translate-x-1" />
          </BubbleButton>

          <div className="card-soft flex items-center gap-4 rounded-3xl p-3 pr-5">
            <div className="qr-keep-white rounded-2xl bg-white p-2 shadow-inner">
              <QRCodeSVG
                value={shopUrl}
                size={84}
                level="M"
                bgColor="#FFFFFF"
                fgColor="#1A1A1C"
              />
            </div>
            <div className="text-left">
              <p className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#1A1A1C]">
                <ScanLine className="h-3.5 w-3.5 text-[#FF4F17]" />
                Scan Shop
              </p>
              <p className="mt-0.5 max-w-[160px] break-all font-mono text-[10px] text-[#5A5854]">
                {shopUrl}
              </p>
            </div>
          </div>
        </motion.div>
      </section>

      {/* Scroll-driven Money Trail through 5 original 3D-style SVG scenes */}
      <section ref={trailRef} className="relative mx-auto max-w-5xl px-5 pb-24 pt-6 sm:px-8">
        {/* Center glowing vertical spine on mobile (strictly behind cards & titles) */}
        <div
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-8 left-1/2 z-0 w-[3px] -translate-x-1/2 rounded-full bg-gradient-to-b from-[#FF4F17] via-[#FF4F17] to-[#059669] opacity-70 md:hidden"
        />

        {/* Center vertical scroll wire (desktop) */}
        <div aria-hidden="true" className="pointer-events-none absolute inset-y-6 left-1/2 z-0 hidden w-16 -translate-x-1/2 md:block">
          <svg className="h-full w-full" viewBox="0 0 64 1000" preserveAspectRatio="none">
            <defs>
              <linearGradient id="moneyTrailGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#FF4F17" />
                <stop offset="58%" stopColor="#FF4F17" />
                <stop offset="72%" stopColor="#059669" />
                <stop offset="100%" stopColor="#059669" />
              </linearGradient>
            </defs>
            <path
              d="M32 0 C 56 160, 8 340, 32 500 C 56 660, 8 840, 32 1000"
              stroke="rgba(26,26,28,0.12)"
              strokeWidth="4"
              fill="none"
            />
            <motion.path
              d="M32 0 C 56 160, 8 340, 32 500 C 56 660, 8 840, 32 1000"
              stroke="url(#moneyTrailGrad)"
              strokeWidth="5"
              strokeLinecap="round"
              fill="none"
              style={reduced ? undefined : { pathLength }}
            />
          </svg>
        </div>

        <div className="relative z-10 space-y-10 md:space-y-14">
          {STAGES.map((stage, idx) => {
            const Scene = stage.Scene;
            const leftSide = idx % 2 === 0;
            return (
              <motion.div
                key={stage.num}
                initial={reduced ? false : { opacity: 0, y: 24 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, amount: 0.35 }}
                transition={{ duration: 0.45 }}
                className="relative z-10 grid items-center gap-5 md:grid-cols-2 md:gap-16"
              >
                <div className={leftSide ? "md:order-1" : "md:order-2"}>
                  <div className="card-soft relative z-10 mx-auto max-w-[260px] rounded-[2rem] p-4 sm:max-w-[290px]">
                    <Scene />
                  </div>
                </div>
                <div
                  className={`relative z-10 text-center md:text-left ${
                    leftSide ? "md:order-2 md:pl-4" : "md:order-1 md:pr-4 md:text-right"
                  }`}
                >
                  <div className="mx-auto inline-block rounded-2xl bg-[var(--rp-bg)] px-4 py-2.5 md:mx-0 md:rounded-none md:bg-transparent md:p-0">
                    <span
                      className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 font-mono text-xs font-extrabold ${
                        stage.tone === "emerald"
                          ? "bg-[#E7F7F0] text-[#046C4E]"
                          : "bg-[#FFF0EB] text-[#C83509]"
                      }`}
                    >
                      {stage.num} · {stage.label}
                    </span>
                    <h2 className="mt-2.5 font-display text-2xl font-black tracking-tight text-[#1A1A1C] sm:text-3xl">
                      {stage.title}
                    </h2>
                  </div>
                </div>
              </motion.div>
            );
          })}
        </div>

        {/* Bottom CTA */}
        <div className="relative z-10 mt-16 text-center">
          <BubbleButton
            type="button"
            onClick={() => navigate("/welcome")}
            className="rounded-full bg-[#FF4F17] px-10 py-4 font-display text-base font-black uppercase tracking-wide text-white shadow-[0_16px_38px_-14px_rgba(255,79,23,0.65)] hover:bg-[#E6420F]"
          >
            Enter ReconPay
            <ArrowRight className="h-4 w-4" />
          </BubbleButton>
        </div>
      </section>
    </div>
  );
}
