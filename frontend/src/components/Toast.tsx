import { createContext, useCallback, useContext, useState, type ReactNode } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";

type ToastTone = "orange" | "green" | "amber" | "ink";

interface ToastItem {
  id: number;
  tone: ToastTone;
  text: string;
}

const ToastCtx = createContext<{
  pushToast: (tone: ToastTone, text: string) => void;
}>({ pushToast: () => {} });

export function useToast() {
  return useContext(ToastCtx);
}

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);

  const pushToast = useCallback((tone: ToastTone, text: string) => {
    const id = Date.now() + Math.random();
    setItems((prev) => [...prev.slice(-3), { id, tone, text }]);
    window.setTimeout(() => {
      setItems((prev) => prev.filter((t) => t.id !== id));
    }, 3600);
  }, []);

  return (
    <ToastCtx.Provider value={{ pushToast }}>
      {children}
      <div
        aria-live="polite"
        className="pointer-events-none fixed inset-x-3 top-14 z-[90] mx-auto flex max-w-sm flex-col gap-2 md:inset-x-auto md:right-4 md:top-4 md:w-full"
      >
        <AnimatePresence>
          {items.map((t) => {
            const toneClass =
              t.tone === "green"
                ? "bg-[#059669] text-white"
                : t.tone === "orange"
                ? "bg-[#FF4F17] text-white"
                : t.tone === "amber"
                ? "bg-[#D97706] text-white"
                : "bg-[#1A1A1C] text-[#F4F2EE]";
            return (
              <motion.div
                key={t.id}
                initial={{ opacity: 0, y: 16, scale: 0.96 }}
                animate={{ opacity: 1, y: 0, scale: 1 }}
                exit={{ opacity: 0, y: 8, scale: 0.96 }}
                className={`pointer-events-auto flex items-center justify-between gap-2.5 rounded-2xl px-4 py-3 text-sm font-medium shadow-xl ${toneClass}`}
              >
                <span className="flex items-center gap-2">
                  {t.tone === "green" && <CheckCircle2 className="h-4 w-4 shrink-0" />}
                  {t.tone === "orange" && <AlertTriangle className="h-4 w-4 shrink-0" />}
                  {t.tone === "amber" && <AlertTriangle className="h-4 w-4 shrink-0" />}
                  {t.tone === "ink" && <Info className="h-4 w-4 shrink-0" />}
                  <span>{t.text}</span>
                </span>
                <button
                  type="button"
                  aria-label="Dismiss"
                  onClick={() => setItems((prev) => prev.filter((x) => x.id !== t.id))}
                  className="opacity-75 hover:opacity-100"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </motion.div>
            );
          })}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  );
}
