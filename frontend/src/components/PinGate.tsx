import { useState, type FormEvent } from "react";
import { AlertTriangle, KeyRound, Loader2, Lock } from "lucide-react";
import { api, ApiError } from "../api/client";
import { AppShell } from "./AppShell";
import { BubbleButton } from "./BubbleButton";

const SESSION_KEY = "reconpay_manager_pin";

export function readStoredPin(): string {
  return sessionStorage.getItem(SESSION_KEY) || "";
}

export function clearStoredPin(): void {
  sessionStorage.removeItem(SESSION_KEY);
}

export function PinGate({
  title,
  onUnlocked,
}: {
  title: string;
  onUnlocked: (pin: string) => void;
}) {
  const [pin, setPin] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    const cleaned = pin.trim();
    if (!cleaned) {
      setError("Enter PIN.");
      return;
    }
    setLoading(true);
    setError(null);
    try {
      await api.verifyPin(cleaned);
      sessionStorage.setItem(SESSION_KEY, cleaned);
      onUnlocked(cleaned);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "PIN check failed.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <AppShell>
      <main className="mx-auto flex min-h-[88vh] max-w-md flex-col justify-center px-4 py-12">
        <div className="card-soft rounded-[2rem] p-7 sm:p-8">
          <div className="mb-5 inline-flex h-12 w-12 items-center justify-center rounded-2xl bg-[#1A1A1C] text-[#FF6A3D]">
            <Lock className="h-5 w-5" />
          </div>
          <h1 className="font-display text-2xl font-black tracking-tight text-[#1A1A1C]">
            {title}
          </h1>
          <p className="mt-1 text-sm text-[#5A5854]">Manager PIN required.</p>

          <form onSubmit={handleSubmit} className="mt-6 space-y-4">
            <div className="relative">
              <KeyRound className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#5A5854]" />
              <input
                type="password"
                autoComplete="off"
                inputMode="numeric"
                placeholder="PIN"
                aria-label="Manager PIN"
                value={pin}
                onChange={(e) => {
                  setPin(e.target.value);
                  if (error) setError(null);
                }}
                className="w-full rounded-2xl border border-[#1A1A1C]/15 bg-white py-3.5 pl-10 pr-4 font-mono text-base text-[#1A1A1C] placeholder-[#8E8A82] focus:border-[#FF4F17]"
              />
            </div>

            {error && (
              <div
                role="alert"
                className="flex items-center gap-2 rounded-xl bg-[#FFF0EB] px-3.5 py-2.5 text-xs font-semibold text-[#C83509]"
              >
                <AlertTriangle className="h-4 w-4 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <BubbleButton
              type="submit"
              disabled={loading}
              className="flex w-full items-center justify-center rounded-2xl bg-[#FF4F17] px-4 py-3.5 text-sm font-bold text-white shadow-lg shadow-[#FF4F17]/25 hover:bg-[#E6420F] disabled:opacity-60"
            >
              {loading ? <Loader2 className="h-4 w-4 animate-spin" /> : <Lock className="h-4 w-4" />}
              {loading ? "Checking..." : "Unlock"}
            </BubbleButton>
          </form>
        </div>
      </main>
    </AppShell>
  );
}
