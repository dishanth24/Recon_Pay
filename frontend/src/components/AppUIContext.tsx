import { createContext, useContext, useEffect, useState, type ReactNode } from "react";

type Theme = "light" | "dark";

const ThemeCtx = createContext<{
  theme: Theme;
  toggleTheme: () => void;
  cmdOpen: boolean;
  setCmdOpen: (open: boolean) => void;
  activityOpen: boolean;
  setActivityOpen: (open: boolean) => void;
  demoMode: boolean;
  setDemoMode: (on: boolean) => void;
  cheatOpen: boolean;
  setCheatOpen: (open: boolean) => void;
}>({
  theme: "light",
  toggleTheme: () => {},
  cmdOpen: false,
  setCmdOpen: () => {},
  activityOpen: false,
  setActivityOpen: () => {},
  demoMode: false,
  setDemoMode: () => {},
  cheatOpen: false,
  setCheatOpen: () => {},
});

export function useAppUI() {
  return useContext(ThemeCtx);
}

export function AppUIProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      return localStorage.getItem("reconpay_theme") === "dark" ? "dark" : "light";
    } catch {
      return "light";
    }
  });
  const [cmdOpen, setCmdOpen] = useState(false);
  const [activityOpen, setActivityOpen] = useState(false);
  const [demoMode, setDemoMode] = useState(false);
  const [cheatOpen, setCheatOpen] = useState(false);

  useEffect(() => {
    const root = document.documentElement;
    if (theme === "dark") {
      root.classList.add("dark");
    } else {
      root.classList.remove("dark");
    }
    try {
      localStorage.setItem("reconpay_theme", theme);
    } catch {
      // ignore storage errors
    }
  }, [theme]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setCmdOpen((v) => !v);
      } else if (e.key === "Escape") {
        setCmdOpen(false);
        setActivityOpen(false);
        setCheatOpen(false);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const toggleTheme = () => setTheme((t) => (t === "light" ? "dark" : "light"));

  return (
    <ThemeCtx.Provider
      value={{
        theme,
        toggleTheme,
        cmdOpen,
        setCmdOpen,
        activityOpen,
        setActivityOpen,
        demoMode,
        setDemoMode,
        cheatOpen,
        setCheatOpen,
      }}
    >
      {children}
    </ThemeCtx.Provider>
  );
}
