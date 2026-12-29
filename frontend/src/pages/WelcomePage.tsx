import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertTriangle, ArrowRight, KeyRound, Loader2, ShieldCheck, ShoppingBag } from "lucide-react";
import { api, ApiError } from "../api/client";
import { BubbleButton } from "../components/BubbleButton";

const CUSTOMER_KEY = "reconpay_customer_session";
const MANAGER_SESSION_KEY = "reconpay_manager_pin"; // sessionStorage ONLY — never localStorage!

export default function WelcomePage() {
  const navigate = useNavigate();
  const [role, setRole] = useState<"choose" | "customer" | "manager">("choose");
  const [displayName, setDisplayName] = useState("");
  const [pin, setPin] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleCustomer(e: FormEvent) {
    e.preventDefault();
    const cleaned = displayName.trim();
    if (!cleaned) {
      setError("Enter your name.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const session = await api.createCustomer(cleaned);
      localStorage.setItem(CUSTOMER_KEY, JSON.stringify(session));
      localStorage.removeItem("reconpay_saved_cart");
      navigate("/shop");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not start.");
    } finally {
      setBusy(false);
    }
  }

  async function handleManager(e: FormEvent) {
    e.preventDefault();
    const cleaned = pin.trim();
    if (!cleaned) {
      setError("Enter Manager PIN.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api.verifyPin(cleaned);
      // Session-only storage: cleared when the tab closes. Never written to localStorage.
      sessionStorage.setItem(MANAGER_SESSION_KEY, cleaned);
      navigate("/incident");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Wrong PIN.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="bg-grid-warm flex min-h-screen flex-col items-center justify-center px-4 py-12 text-[#1A1A1C]">
      <div aria-hidden="true" className="trail-line-orange trail-glow-orange fixed inset-x-0 top-0 z-50 h-[3px]" />

      <Link to="/" className="mb-8 inline-flex items-center gap-2.5">
        <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#1A1A1C] font-display text-sm font-black text-[#FF6A3D]">
          R
        </span>
        <span className="font-display text-lg font-extrabold tracking-tight">ReconPay</span>
      </Link>

      <div className="card-soft w-full max-w-lg rounded-[2rem] p-6 sm:p-8">
        {role === "choose" && (
          <>
            <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-[#FF4F17]">
              Welcome
            </p>
            <h1 className="mt-1 font-display text-3xl font-black tracking-tight">
              Continue as
            </h1>
            <div className="mt-6 grid gap-3 sm:grid-cols-2">
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setRole("customer");
                }}
                className="group rounded-3xl border-2 border-[#1A1A1C]/12 bg-white p-5 text-left transition hover:border-[#059669]"
              >
                <span className="inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-[#E7F7F0] text-[#059669]">
                  <ShoppingBag className="h-5 w-5" />
                </span>
                <h2 className="mt-4 font-display text-lg font-black">Customer</h2>
                <p className="mt-0.5 text-xs text-[#5A5854]">Name only · Shop & wallet</p>
              </button>

              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setRole("manager");
                }}
                className="group rounded-3xl border-2 border-[#1A1A1C]/12 bg-[#1A1A1C] p-5 text-left text-white transition hover:border-[#FF4F17]"
              >
                <span className="inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-[#FF4F17]/20 text-[#FF8559]">
                  <ShieldCheck className="h-5 w-5" />
                </span>
                <h2 className="mt-4 font-display text-lg font-black">Manager</h2>
                <p className="mt-0.5 text-xs text-zinc-400">PIN · War Room & Control</p>
              </button>
            </div>
          </>
        )}

        {role === "customer" && (
          <form onSubmit={handleCustomer} className="space-y-4">
            <button
              type="button"
              onClick={() => setRole("choose")}
              className="text-xs font-bold text-[#5A5854] hover:text-[#1A1A1C]"
            >
              ← Back
            </button>
            <h1 className="font-display text-2xl font-black">Customer entry</h1>
            <input
              type="text"
              autoFocus
              maxLength={80}
              placeholder="Display name (e.g. Priya)"
              value={displayName}
              onChange={(e) => {
                setDisplayName(e.target.value);
                if (error) setError(null);
              }}
              className="w-full rounded-2xl border border-[#1A1A1C]/15 bg-white px-4 py-3.5 text-sm font-medium"
            />
            {error && (
              <p role="alert" className="flex items-center gap-1.5 text-xs font-bold text-[#C83509]">
                <AlertTriangle className="h-4 w-4" />
                {error}
              </p>
            )}
            <BubbleButton
              type="submit"
              disabled={busy}
              className="w-full rounded-2xl bg-[#059669] py-3.5 text-sm font-bold text-white"
            >
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ArrowRight className="h-4 w-4" />}
              Open Shop
            </BubbleButton>
          </form>
        )}

        {role === "manager" && (
          <form onSubmit={handleManager} className="space-y-4">
            <button
              type="button"
              onClick={() => setRole("choose")}
              className="text-xs font-bold text-[#5A5854] hover:text-[#1A1A1C]"
            >
              ← Back
            </button>
            <h1 className="font-display text-2xl font-black">Manager PIN</h1>
            <p className="text-xs text-[#5A5854]">Checked on server · cleared when tab closes.</p>
            <div className="relative">
              <KeyRound className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#5A5854]" />
              <input
                type="password"
                autoFocus
                autoComplete="off"
                inputMode="numeric"
                placeholder="PIN"
                value={pin}
                onChange={(e) => {
                  setPin(e.target.value);
                  if (error) setError(null);
                }}
                className="w-full rounded-2xl border border-[#1A1A1C]/15 bg-white py-3.5 pl-10 pr-4 font-mono text-base"
              />
            </div>
            {error && (
              <p role="alert" className="flex items-center gap-1.5 text-xs font-bold text-[#C83509]">
                <AlertTriangle className="h-4 w-4" />
                {error}
              </p>
            )}
            <BubbleButton
              type="submit"
              disabled={busy}
              className="w-full rounded-2xl bg-[#FF4F17] py-3.5 text-sm font-bold text-white"
            >
              {busy ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
              Enter War Room
            </BubbleButton>
          </form>
        )}
      </div>

      <p className="mt-6 text-xs font-medium text-[#5A5854]">
        QR visitors go straight to <Link to="/shop" className="font-bold text-[#1A1A1C] underline">/shop</Link>
      </p>
    </div>
  );
}
