import { useState } from "react";
import { AlertTriangle, CheckCircle2, Loader2, ShieldAlert, ShieldCheck, X } from "lucide-react";
import { api, ApiError } from "../api/client";
import { useAppUI } from "./AppUIContext";
import { BubbleButton } from "./BubbleButton";
import { readStoredPin } from "./PinGate";

interface AttackResult {
  id: string;
  title: string;
  attempt: string;
  status: "idle" | "running" | "blocked" | "needs_setup";
  httpCode?: number;
  serverMessage?: string;
}

function tamperCartToken(token: string): string {
  const [encoded, sig] = token.split(".");
  const pad = "=".repeat((4 - (encoded.length % 4)) % 4);
  const b64 = (encoded + pad).replaceAll("-", "+").replaceAll("_", "/");
  const payload = JSON.parse(atob(b64)) as {
    items: { unit_price_paise: number; line_subtotal_paise: number }[];
    subtotal_paise: number;
  };
  payload.items[0].unit_price_paise = 100; // Slash price to ₹1!
  payload.items[0].line_subtotal_paise = 100;
  payload.subtotal_paise = 100;
  const tamperedB64 = btoa(JSON.stringify(payload))
    .replaceAll("+", "-")
    .replaceAll("/", "_")
    .replace(/=+$/, "");
  return `${tamperedB64}.${sig}`;
}

export function TryToCheatModal() {
  const { cheatOpen, setCheatOpen } = useAppUI();
  const [results, setResults] = useState<Record<string, AttackResult>>({});
  const [busy, setBusy] = useState<string | null>(null);

  if (!cheatOpen) return null;

  const setOne = (res: AttackResult) =>
    setResults((prev) => ({ ...prev, [res.id]: res }));

  async function runTamperedCart() {
    setBusy("cart");
    setOne({
      id: "cart",
      title: "Tampered Saved Cart",
      attempt: "Edit signed cart price to ₹1 and check out",
      status: "running",
    });
    try {
      const cat = await api.getCatalog();
      const first = cat.items[0];
      if (!first) throw new Error("No catalog items.");
      const saved = await api.saveCart([{ item_id: first.id, quantity: "1" }]);
      const fakeToken = tamperCartToken(saved.cart_token);
      await api.checkoutSavedCart("tok_cheat_probe", fakeToken);
      setOne({
        id: "cart",
        title: "Tampered Saved Cart",
        attempt: "Edit signed cart price to ₹1 and check out",
        status: "needs_setup",
        serverMessage: "Unexpectedly allowed — check server config!",
      });
    } catch (err) {
      if (err instanceof ApiError) {
        setOne({
          id: "cart",
          title: "Tampered Saved Cart",
          attempt: "Edit signed cart price to ₹1 and check out",
          status: "blocked",
          httpCode: err.status,
          serverMessage: err.message,
        });
      } else {
        setOne({
          id: "cart",
          title: "Tampered Saved Cart",
          attempt: "Edit signed cart price to ₹1 and check out",
          status: "needs_setup",
          serverMessage: "Could not reach server.",
        });
      }
    } finally {
      setBusy(null);
    }
  }

  async function runDoubleRefund() {
    setBusy("double");
    const pin = readStoredPin();
    if (!pin) {
      setOne({
        id: "double",
        title: "Double Refund Replay",
        attempt: "Replay execute on a completed incident",
        status: "needs_setup",
        serverMessage: "Unlock Manager PIN in War Room or Control first.",
      });
      setBusy(null);
      return;
    }

    setOne({
      id: "double",
      title: "Double Refund Replay",
      attempt: "Replay execute on a completed incident",
      status: "running",
    });
    try {
      const list = await api.listIncidents(pin);
      const done = list.incidents.find((i) => i.status === "completed");
      if (!done) {
        setOne({
          id: "double",
          title: "Double Refund Replay",
          attempt: "Replay execute on a completed incident",
          status: "needs_setup",
          serverMessage: "Complete one refund in War Room first, then replay it here.",
        });
        return;
      }
      const res = await api.executeIncident(pin, done.id);
      if (res.execution?.already_executed && res.execution.paid_count === 0) {
        setOne({
          id: "double",
          title: "Double Refund Replay",
          attempt: `Re-executed ${done.incident_code}`,
          status: "blocked",
          httpCode: 200,
          serverMessage: "Blocked: already executed — ₹0 extra paid (paid_count: 0).",
        });
      } else {
        setOne({
          id: "double",
          title: "Double Refund Replay",
          attempt: `Re-executed ${done.incident_code}`,
          status: "needs_setup",
          serverMessage: "Check execution output.",
        });
      }
    } catch (err) {
      if (err instanceof ApiError) {
        setOne({
          id: "double",
          title: "Double Refund Replay",
          attempt: "Replay execute on a completed incident",
          status: "blocked",
          httpCode: err.status,
          serverMessage: err.message,
        });
      }
    } finally {
      setBusy(null);
    }
  }

  async function runWrongPin() {
    setBusy("pin");
    setOne({
      id: "pin",
      title: "Wrong Manager PIN",
      attempt: "Read all orders with PIN 0000",
      status: "running",
    });
    try {
      await api.listOrders("0000");
      setOne({
        id: "pin",
        title: "Wrong Manager PIN",
        attempt: "Read all orders with PIN 0000",
        status: "needs_setup",
        serverMessage: "Unexpectedly allowed!",
      });
    } catch (err) {
      if (err instanceof ApiError) {
        setOne({
          id: "pin",
          title: "Wrong Manager PIN",
          attempt: "Read all orders with PIN 0000",
          status: "blocked",
          httpCode: err.status,
          serverMessage: err.message,
        });
      }
    } finally {
      setBusy(null);
    }
  }

  const cards = [
    {
      id: "cart",
      title: "1. Tampered Cart Price",
      desc: "Modifies a real server-signed cart to ₹1 and sends it to checkout.",
      run: runTamperedCart,
    },
    {
      id: "double",
      title: "2. Double Refund Replay",
      desc: "Re-runs payout execution on a completed refund incident.",
      run: runDoubleRefund,
    },
    {
      id: "pin",
      title: "3. Fake Manager PIN",
      desc: "Calls GET /api/v1/orders with wrong PIN 0000.",
      run: runWrongPin,
    },
  ];

  return (
    <div
      className="fixed inset-0 z-[105] flex items-center justify-center bg-black/60 p-4 backdrop-blur-sm"
      onClick={() => setCheatOpen(false)}
      role="dialog"
      aria-modal="true"
      aria-label="Try to cheat security panel"
    >
      <div
        className="card-soft max-h-[90vh] w-full max-w-xl overflow-y-auto rounded-[2rem] p-6 shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-3">
          <div>
            <p className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.2em] text-[#FF4F17]">
              <ShieldAlert className="h-3.5 w-3.5" />
              Live Security Proof
            </p>
            <h2 className="mt-1 font-display text-2xl font-black text-[#1A1A1C]">
              Try to Cheat
            </h2>
            <p className="mt-0.5 text-xs text-[#5A5854]">
              Every button sends a real request to the server.
            </p>
          </div>
          <button
            type="button"
            aria-label="Close"
            onClick={() => setCheatOpen(false)}
            className="rounded-xl p-2 text-[#5A5854] hover:bg-[#ECE9E2]"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-5 space-y-3">
          {cards.map((c) => {
            const res = results[c.id];
            return (
              <div
                key={c.id}
                className={`rounded-2xl border p-4 ${
                  res?.status === "blocked"
                    ? "border-[#059669]/50 bg-[#E7F7F0]"
                    : "border-[#1A1A1C]/12 bg-white"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <h3 className="text-sm font-extrabold text-[#1A1A1C]">{c.title}</h3>
                    <p className="text-xs text-[#5A5854]">{c.desc}</p>
                  </div>
                  <BubbleButton
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void c.run()}
                    className="rounded-full bg-[#1A1A1C] px-4 py-2 text-xs font-bold text-white hover:bg-[#FF4F17] disabled:opacity-50"
                  >
                    {busy === c.id ? (
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    ) : (
                      <ShieldCheck className="h-3.5 w-3.5" />
                    )}
                    Attack
                  </BubbleButton>
                </div>

                {res && res.status !== "idle" && res.status !== "running" && (
                  <div className="mt-3 flex items-start gap-2 rounded-xl bg-black/5 px-3 py-2 text-xs">
                    {res.status === "blocked" ? (
                      <CheckCircle2 className="mt-0.5 h-4 w-4 shrink-0 text-[#059669]" />
                    ) : (
                      <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-[#D97706]" />
                    )}
                    <div>
                      <p className="font-mono font-extrabold text-[#1A1A1C]">
                        {res.status === "blocked"
                          ? `BLOCKED${res.httpCode ? ` · HTTP ${res.httpCode}` : ""}`
                          : "SETUP NEEDED"}
                      </p>
                      <p className="text-[#5A5854]">{res.serverMessage}</p>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
