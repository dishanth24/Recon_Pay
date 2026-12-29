import { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import {
  Activity,
  Home,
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
import { api, type CatalogItem } from "../api/client";
import { formatINR } from "../utils/format";
import { fuzzyScore } from "../utils/fuzzy";
import { useAppUI } from "./AppUIContext";
import { CategoryIcon } from "./CategoryIcon";

export function CommandPalette() {
  const {
    cmdOpen,
    setCmdOpen,
    theme,
    toggleTheme,
    setActivityOpen,
    setDemoMode,
    demoMode,
    setCheatOpen,
  } = useAppUI();
  const navigate = useNavigate();
  const [query, setQuery] = useState("");
  const [items, setItems] = useState<CatalogItem[]>([]);

  useEffect(() => {
    if (!cmdOpen) {
      setQuery("");
      return;
    }
    api
      .getCatalog()
      .then((d) => setItems(d.items))
      .catch(() => {});
  }, [cmdOpen]);

  const actions = useMemo(
    () => [
      { id: "home", label: "Home — Money Trail", icon: Home, run: () => navigate("/") },
      { id: "live", label: "Live Detection (PIN)", icon: Radar, run: () => navigate("/live") },
      { id: "shop", label: "Shop (120+ items)", icon: ShoppingBag, run: () => navigate("/shop") },
      { id: "control", label: "Control Panel (PIN)", icon: Sliders, run: () => navigate("/control") },
      { id: "warroom", label: "War Room (PIN)", icon: ShieldCheck, run: () => navigate("/incident") },
      { id: "theme", label: theme === "dark" ? "Switch to Light Theme" : "Switch to Dark Theme", icon: theme === "dark" ? Sun : Moon, run: () => toggleTheme() },
      { id: "activity", label: "Open Live Activity Feed", icon: Activity, run: () => setActivityOpen(true) },
      { id: "demo", label: demoMode ? "Stop Guided Demo Mode" : "Start Guided Demo Mode", icon: PlayCircle, run: () => setDemoMode(!demoMode) },
      { id: "cheat", label: "Try to Cheat (Security Proof)", icon: ShieldAlert, run: () => setCheatOpen(true) },
    ],
    [navigate, theme, toggleTheme, setActivityOpen, setDemoMode, demoMode, setCheatOpen]
  );

  const matchedActions = useMemo(() => {
    if (!query.trim()) return actions;
    return actions.filter((a) => fuzzyScore(query, a.label) > 0);
  }, [actions, query]);

  const matchedItems = useMemo(() => {
    const q = query.trim();
    if (!q) return [];
    return items
      .map((item) => ({ item, score: fuzzyScore(q, item.name, item.category) }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 6)
      .map((x) => x.item);
  }, [items, query]);

  if (!cmdOpen) return null;

  return (
    <div
      className="fixed inset-0 z-[100] flex items-start justify-center bg-black/55 px-4 pt-20 backdrop-blur-sm"
      onClick={() => setCmdOpen(false)}
      role="dialog"
      aria-modal="true"
      aria-label="Command palette"
    >
      <div
        className="card-soft w-full max-w-lg overflow-hidden rounded-3xl shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 border-b border-[#1A1A1C]/10 px-4 py-3.5">
          <Search className="h-4 w-4 text-[#FF4F17]" />
          <input
            type="text"
            autoFocus
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Jump anywhere or search 120+ items..."
            className="flex-1 bg-transparent text-sm font-medium outline-none"
          />
          <button
            type="button"
            aria-label="Close search"
            onClick={() => setCmdOpen(false)}
            className="rounded-lg p-1 text-[#5A5854] hover:bg-[#ECE9E2]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="max-h-[60vh] overflow-y-auto p-2">
          {matchedItems.length > 0 && (
            <div className="mb-2">
              <p className="px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-[#5A5854]">
                Store Items
              </p>
              {matchedItems.map((it) => (
                <button
                  key={it.id}
                  type="button"
                  onClick={() => {
                    navigate(`/shop?q=${encodeURIComponent(it.name)}`);
                    setCmdOpen(false);
                  }}
                  className="flex w-full items-center justify-between rounded-xl px-3 py-2 text-left text-sm hover:bg-[#FFF0EB]"
                >
                  <span className="inline-flex items-center gap-2 font-semibold">
                    <CategoryIcon category={it.category} className="h-4 w-4 text-[#FF4F17]" />
                    {it.name}
                  </span>
                  <span className="font-mono text-xs font-bold text-[#5A5854]">
                    {formatINR(it.unit_price_paise)}
                  </span>
                </button>
              ))}
            </div>
          )}

          <p className="px-3 py-1 text-[10px] font-bold uppercase tracking-wider text-[#5A5854]">
            Actions
          </p>
          {matchedActions.map((a) => {
            const Icon = a.icon;
            return (
              <button
                key={a.id}
                type="button"
                onClick={() => {
                  a.run();
                  setCmdOpen(false);
                }}
                className="flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-sm font-semibold hover:bg-[#ECE9E2]"
              >
                <Icon className="h-4 w-4 text-[#FF4F17]" />
                {a.label}
              </button>
            );
          })}
          {matchedActions.length === 0 && matchedItems.length === 0 && (
            <p className="px-3 py-6 text-center text-xs text-[#5A5854]">No matches.</p>
          )}
        </div>
      </div>
    </div>
  );
}
