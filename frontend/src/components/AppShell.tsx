import { useState, type ReactNode } from "react";
import { Link, useLocation } from "react-router-dom";
import {
  Activity,
  Home,
  Menu,
  Moon,
  PlayCircle,
  Radar,
  Search,
  ShieldAlert,
  ShieldCheck,
  ShoppingBag,
  Sliders,
  Sun,
  X,
} from "lucide-react";
import { useAppUI } from "./AppUIContext";

const NAV_ITEMS = [
  { to: "/", label: "Trail", icon: Home },
  { to: "/live", label: "Live Detection", icon: Radar },
  { to: "/shop", label: "Shop", icon: ShoppingBag },
  { to: "/control", label: "Control", icon: Sliders },
  { to: "/incident", label: "War Room", icon: ShieldCheck },
];

export function AppShell({
  children,
  trailTone = "orange",
}: {
  children: ReactNode;
  trailTone?: "orange" | "emerald";
}) {
  const location = useLocation();
  const [hovered, setHovered] = useState(false);
  const [mobileMenuOpen, setMobileMenuOpen] = useState(false);
  const {
    theme,
    toggleTheme,
    setCmdOpen,
    setActivityOpen,
    demoMode,
    setDemoMode,
    setCheatOpen,
  } = useAppUI();

  const trailBarClass =
    trailTone === "emerald"
      ? "trail-line-emerald trail-glow-emerald"
      : "trail-line-orange trail-glow-orange";

  return (
    <div className="bg-grid-warm min-h-screen text-[#1A1A1C]">
      {/* Signature glowing top Money Trail thread */}
      <div
        aria-hidden="true"
        className={`fixed inset-x-0 top-0 z-50 h-[3px] ${trailBarClass}`}
      />

      {/* Desktop hover-expanding charcoal sidebar */}
      <aside
        aria-label="Primary navigation"
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        className={`fixed inset-y-0 left-0 z-40 hidden flex-col justify-between bg-[#1A1A1C] text-[#F4F2EE] shadow-xl transition-[width] duration-200 md:flex ${
          hovered ? "w-56" : "w-[72px]"
        }`}
      >
        <div className="flex flex-col gap-5 p-3 pt-5">
          <Link to="/" className="flex items-center gap-3 rounded-xl px-2 py-1.5" aria-label="ReconPay Home">
            <span
              className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-xl font-display text-sm font-black text-white ${
                trailTone === "emerald" ? "bg-[#059669]" : "bg-[#FF4F17]"
              }`}
            >
              R
            </span>
            {hovered && (
              <span className="truncate font-display text-sm font-black tracking-tight text-white">
                ReconPay
              </span>
            )}
          </Link>

          <nav className="flex flex-col gap-1">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const active =
                item.to === "/"
                  ? location.pathname === "/"
                  : location.pathname.startsWith(item.to);
              return (
                <Link
                  key={item.to}
                  to={item.to}
                  title={item.label}
                  className={`relative flex items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-semibold transition ${
                    active
                      ? trailTone === "emerald"
                        ? "bg-[#059669]/25 text-white"
                        : "bg-[#FF4F17]/25 text-white"
                      : "text-zinc-400 hover:bg-white/5 hover:text-white"
                  }`}
                >
                  {active && (
                    <span
                      aria-hidden="true"
                      className={`absolute bottom-2 left-0 top-2 w-1 rounded-r-full ${
                        trailTone === "emerald" ? "bg-[#34D399]" : "bg-[#FF4F17]"
                      }`}
                    />
                  )}
                  <Icon className="h-5 w-5 shrink-0" />
                  {hovered && <span className="truncate">{item.label}</span>}
                </Link>
              );
            })}
          </nav>
        </div>

        {/* Utility triggers */}
        <div className="flex flex-col gap-1 p-3 pb-4">
          <button
            type="button"
            onClick={() => setCmdOpen(true)}
            title="Search (Ctrl+K)"
            className="flex items-center gap-3 rounded-xl px-3 py-2 text-xs font-semibold text-zinc-400 hover:bg-white/5 hover:text-white"
          >
            <Search className="h-4 w-4 shrink-0" />
            {hovered && (
              <span className="flex w-full items-center justify-between">
                Search <kbd className="rounded bg-white/10 px-1.5 py-0.5 text-[9px]">Ctrl+K</kbd>
              </span>
            )}
          </button>
          <button
            type="button"
            onClick={() => setActivityOpen(true)}
            title="Activity Feed"
            className="flex items-center gap-3 rounded-xl px-3 py-2 text-xs font-semibold text-zinc-400 hover:bg-white/5 hover:text-white"
          >
            <Activity className="h-4 w-4 shrink-0" />
            {hovered && <span>Activity</span>}
          </button>
          <button
            type="button"
            onClick={() => setCheatOpen(true)}
            title="Try to Cheat"
            className="flex items-center gap-3 rounded-xl px-3 py-2 text-xs font-semibold text-[#FF9B7B] hover:bg-[#FF4F17]/15"
          >
            <ShieldAlert className="h-4 w-4 shrink-0" />
            {hovered && <span>Try to Cheat</span>}
          </button>
          <button
            type="button"
            onClick={() => setDemoMode(!demoMode)}
            title="Guided Demo Mode"
            className={`flex items-center gap-3 rounded-xl px-3 py-2 text-xs font-semibold transition ${
              demoMode ? "bg-[#059669]/25 text-[#6EE7B7]" : "text-zinc-400 hover:bg-white/5 hover:text-white"
            }`}
          >
            <PlayCircle className="h-4 w-4 shrink-0" />
            {hovered && <span>Demo Mode</span>}
          </button>
          <button
            type="button"
            onClick={toggleTheme}
            title="Toggle theme"
            aria-label="Toggle dark or light theme"
            className="flex items-center gap-3 rounded-xl px-3 py-2 text-xs font-semibold text-zinc-400 hover:bg-white/5 hover:text-white"
          >
            {theme === "dark" ? (
              <Sun className="h-4 w-4 shrink-0 text-[#FBBF24]" />
            ) : (
              <Moon className="h-4 w-4 shrink-0" />
            )}
            {hovered && <span>{theme === "dark" ? "Light mode" : "Dark mode"}</span>}
          </button>
        </div>
      </aside>

      {/* Content — shifts down cleanly when Demo Mode bar is visible */}
      <div
        className={`pb-24 transition-[padding] duration-200 md:pb-8 md:pl-[72px] ${
          demoMode ? "pt-14" : ""
        }`}
      >
        {children}
      </div>

      {/* Mobile bottom bar + tap-to-open tools sheet */}
      {mobileMenuOpen && (
        <div
          className="fixed inset-0 z-50 flex items-end bg-black/50 backdrop-blur-sm md:hidden"
          onClick={() => setMobileMenuOpen(false)}
        >
          <div
            className="card-charcoal w-full space-y-2 rounded-t-3xl p-5 pb-8"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="mb-2 flex items-center justify-between">
              <span className="font-display text-sm font-black uppercase tracking-wider text-zinc-300">
                Tools
              </span>
              <button
                type="button"
                onClick={() => setMobileMenuOpen(false)}
                className="rounded-lg p-1 text-zinc-400"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="grid grid-cols-2 gap-2.5 text-xs font-bold">
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  setCmdOpen(true);
                }}
                className="flex items-center gap-2 rounded-2xl bg-white/10 p-3.5 text-white"
              >
                <Search className="h-4 w-4 text-[#FF8559]" />
                Search
              </button>
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  toggleTheme();
                }}
                className="flex items-center gap-2 rounded-2xl bg-white/10 p-3.5 text-white"
              >
                {theme === "dark" ? <Sun className="h-4 w-4 text-[#FBBF24]" /> : <Moon className="h-4 w-4" />}
                {theme === "dark" ? "Light" : "Dark"}
              </button>
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  setActivityOpen(true);
                }}
                className="flex items-center gap-2 rounded-2xl bg-white/10 p-3.5 text-white"
              >
                <Activity className="h-4 w-4 text-[#6EE7B7]" />
                Activity
              </button>
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  setCheatOpen(true);
                }}
                className="flex items-center gap-2 rounded-2xl bg-[#FF4F17]/25 p-3.5 text-[#FF9B7B]"
              >
                <ShieldAlert className="h-4 w-4" />
                Try to Cheat
              </button>
              <button
                type="button"
                onClick={() => {
                  setMobileMenuOpen(false);
                  setDemoMode(!demoMode);
                }}
                className="col-span-2 flex items-center justify-center gap-2 rounded-2xl bg-[#059669]/25 p-3.5 text-[#6EE7B7]"
              >
                <PlayCircle className="h-4 w-4" />
                {demoMode ? "Stop Demo Mode" : "Start Guided Demo Mode"}
              </button>
            </div>
          </div>
        </div>
      )}

      <nav
        aria-label="Mobile navigation"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-white/10 bg-[#1A1A1C]/95 px-2 pb-[env(safe-area-inset-bottom)] backdrop-blur md:hidden"
      >
        <div className="mx-auto grid max-w-md grid-cols-6 gap-1 py-1.5">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const active =
              item.to === "/"
                ? location.pathname === "/"
                : location.pathname.startsWith(item.to);
            return (
              <Link
                key={item.to}
                to={item.to}
                className={`flex min-h-[48px] flex-col items-center justify-center gap-0.5 rounded-xl text-[10px] font-semibold transition ${
                  active
                    ? trailTone === "emerald"
                      ? "bg-[#059669]/25 text-[#6EE7B7]"
                      : "bg-[#FF4F17]/25 text-[#FF9B7B]"
                    : "text-zinc-400"
                }`}
              >
                <Icon className="h-4 w-4" />
                <span className="truncate">{item.label === "Live Detection" ? "Live" : item.label}</span>
              </Link>
            );
          })}
          <button
            type="button"
            onClick={() => setMobileMenuOpen(true)}
            className="flex min-h-[48px] flex-col items-center justify-center gap-0.5 rounded-xl text-[10px] font-semibold text-zinc-400"
          >
            <Menu className="h-4 w-4" />
            <span>More</span>
          </button>
        </div>
      </nav>
    </div>
  );
}
