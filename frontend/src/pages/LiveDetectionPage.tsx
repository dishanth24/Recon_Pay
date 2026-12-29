import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  ExternalLink,
  Loader2,
  Lock,
  Radar,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldCheck,
  ShoppingBag,
  Undo2,
  Zap,
} from "lucide-react";
import { api, ApiError, type LiveDetectionState } from "../api/client";
import { AppShell } from "../components/AppShell";
import { BubbleButton } from "../components/BubbleButton";
import { CoinBurst } from "../components/CoinBurst";
import { HoldToApprove } from "../components/HoldToApprove";
import { clearStoredPin, PinGate, readStoredPin } from "../components/PinGate";
import { StatusBadge } from "../components/StatusBadge";
import { useToast } from "../components/Toast";
import { usePolling } from "../hooks/usePolling";
import { formatDateTime, formatINR, formatQty } from "../utils/format";

export default function LiveDetectionPage() {
  const [pin, setPin] = useState<string>(() => readStoredPin());
  if (!pin) {
    return <PinGate title="Live Detection" onUnlocked={(v) => setPin(v)} />;
  }
  return (
    <LiveDetectionConsole
      pin={pin}
      onLock={() => {
        clearStoredPin();
        setPin("");
      }}
    />
  );
}

function StepBadge({
  num,
  done,
  unlocked,
}: {
  num: number;
  done: boolean;
  unlocked: boolean;
}) {
  return (
    <span
      className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full font-mono text-sm font-black ${
        done
          ? "bg-[#059669] text-white"
          : unlocked
          ? "bg-[#FF4F17] text-white"
          : "bg-[#ECE9E2] text-[#5A5854]"
      }`}
    >
      {done ? <CheckCircle2 className="h-5 w-5" /> : num}
    </span>
  );
}

function LiveDetectionConsole({ pin, onLock }: { pin: string; onLock: () => void }) {
  const { pushToast } = useToast();
  const [state, setState] = useState<LiveDetectionState | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState<
    "step1" | "step2" | "buy" | "fix" | "audit" | "approve" | "refund" | "reset" | null
  >(null);
  const [coinBurstKey, setCoinBurstKey] = useState(0);

  const [priceInput, setPriceInput] = useState("150");
  const [customerName, setCustomerName] = useState("Aarav");
  const [qtyInput, setQtyInput] = useState("2");

  const loadState = useCallback(async () => {
    try {
      const data = await api.getLiveState(pin);
      setState(data);
      setError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onLock();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Could not load Live Detection.");
    } finally {
      setLoading(false);
    }
  }, [pin, onLock]);

  useEffect(() => {
    void loadState();
  }, [loadState]);

  usePolling(
    () => {
      if (busy === null) return loadState();
    },
    4000,
    true
  );

  async function handleStep1(e: FormEvent) {
    e.preventDefault();
    if (!priceInput.trim()) {
      setError("Enter a price for Apple.");
      return;
    }
    setBusy("step1");
    setError(null);
    try {
      const data = await api.liveStep1Approve(pin, {
        price_rs: priceInput.trim(),
        approver_label: "Manager",
      });
      setState(data);
      pushToast(
        "green",
        `Approved ${data.products.parent.name}: ${formatINR(data.step1.approved_price_paise)}/${data.products.parent.unit}`
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not save approved price.");
    } finally {
      setBusy(null);
    }
  }

  async function handleStep2Glitch() {
    setBusy("step2");
    setError(null);
    try {
      const data = await api.liveStep2Glitch(pin);
      setState(data);
      pushToast("orange", "Detected by ReconPay!");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not run glitch.");
    } finally {
      setBusy(null);
    }
  }

  async function handleStep3Buy(e: FormEvent) {
    e.preventDefault();
    if (!customerName.trim() || !qtyInput.trim()) {
      setError("Enter customer name and quantity.");
      return;
    }
    setBusy("buy");
    setError(null);
    try {
      const data = await api.liveStep3Buy(pin, {
        customer_name: customerName.trim(),
        quantity: qtyInput.trim(),
      });
      setState(data);
      if (data.last_order) {
        pushToast(
          "ink",
          `${customerName.trim()} paid ${formatINR(data.last_order.paid_paise)} (${data.last_order.order_number})`
        );
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Checkout failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleFixPrice() {
    setBusy("fix");
    setError(null);
    try {
      const data = await api.liveStep3FixPrice(pin);
      setState(data);
      const verdict = data.incident?.current_plan?.audit_verdict;
      if (data.step4.has_affected_orders) {
        pushToast(
          verdict === "PASS" ? "green" : "amber",
          `Price restored · Audit: ${verdict || "REVIEW"}`
        );
      } else {
        pushToast("amber", "Price restored · No customers affected yet");
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not fix price.");
    } finally {
      setBusy(null);
    }
  }

  async function handleAudit() {
    setBusy("audit");
    setError(null);
    try {
      const data = await api.liveStep4Audit(pin);
      setState(data);
      const verdict = data.incident?.current_plan?.audit_verdict;
      pushToast(
        verdict === "PASS" ? "green" : verdict === "REJECT" ? "orange" : "amber",
        `Audit: ${verdict}`
      );
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Audit failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleApprove() {
    const plan = state?.incident?.current_plan;
    if (!plan?.plan_hash) return;
    setBusy("approve");
    setError(null);
    try {
      const data = await api.liveStep4Approve(pin, {
        plan_id: plan.id,
        plan_hash: plan.plan_hash,
        approver_label: "Manager",
      });
      setState(data);
      pushToast("green", "Approval signed");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Approval failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleRefund() {
    setBusy("refund");
    setError(null);
    try {
      const data = await api.liveStep4Refund(pin);
      setState(data);
      if (data.execution?.already_executed) {
        pushToast("amber", "Already refunded once (duplicate blocked)");
      } else {
        setCoinBurstKey((k) => k + 1);
        pushToast(
          "green",
          `Refunded ${formatINR(data.execution?.total_paid_now_paise ?? data.step4.total_refund_paise)}`
        );
      }
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Refund failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleStartAgain() {
    setBusy("reset");
    setError(null);
    try {
      const data = await api.liveReset(pin);
      setState(data);
      setPriceInput("150");
      setCustomerName("Aarav");
      setQtyInput("2");
      pushToast("green", "Live Detection demo reset");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Could not reset demo.");
    } finally {
      setBusy(null);
    }
  }

  const incident = state?.incident ?? null;
  const plan = incident?.current_plan ?? null;
  const hasAffected = Boolean(state?.step4.has_affected_orders && state.step4.total_refund_paise > 0);
  const isRefundCompleted = Boolean(
    hasAffected && (incident?.status === "completed" || plan?.approval_status === "executed")
  );
  const canApprove = Boolean(
    hasAffected &&
      plan?.audit_verdict === "PASS" &&
      plan.approval_status !== "active" &&
      plan.approval_status !== "executed"
  );
  const canRefund = Boolean(hasAffected && plan?.approval_status === "active");

  return (
    <AppShell trailTone={isRefundCompleted ? "emerald" : "orange"}>
      <CoinBurst triggerKey={coinBurstKey} />

      <main className="mx-auto max-w-4xl space-y-5 px-4 pt-6 sm:px-6 sm:pt-8">
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.2em] text-[#FF4F17]">
              <Radar className="h-3.5 w-3.5" />
              Auto-Detection Demo
            </p>
            <h1 className="font-display text-3xl font-black tracking-tight text-[#1A1A1C] sm:text-4xl">
              Live Detection
            </h1>
            <p className="mt-1 text-xs font-medium text-[#5A5854]">
              Apple → Shimla Apple (variant) vs Beans · Zero complaint required
            </p>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              aria-label="Refresh"
              onClick={() => void loadState()}
              className="flex h-9 w-9 items-center justify-center rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] text-[#1A1A1C]"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            </button>
            <BubbleButton
              type="button"
              disabled={busy !== null}
              onClick={() => void handleStartAgain()}
              className="rounded-full border border-[#FF4F17]/35 bg-[#FFF0EB] px-4 py-2 text-xs font-bold text-[#C83509]"
            >
              {busy === "reset" ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <RotateCcw className="h-3.5 w-3.5" />
              )}
              Start again
            </BubbleButton>
            <button
              type="button"
              onClick={onLock}
              className="inline-flex items-center gap-1.5 rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] px-3.5 py-2 text-xs font-bold text-[#1A1A1C]"
            >
              <Lock className="h-3.5 w-3.5" />
              Lock
            </button>
          </div>
        </header>

        {error && (
          <div
            role="alert"
            className="flex items-center gap-2 rounded-2xl border border-[#FF4F17]/35 bg-[#FFF0EB] px-4 py-3 text-xs font-bold text-[#C83509]"
          >
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {loading && !state ? (
          <div className="space-y-4">
            <div className="h-32 animate-pulse rounded-3xl bg-[#ECE9E2]" />
            <div className="h-32 animate-pulse rounded-3xl bg-[#ECE9E2]" />
          </div>
        ) : state ? (
          <div className="space-y-5">
            {/* Live product strip */}
            <section className="grid gap-3 sm:grid-cols-3">
              {[
                {
                  label: "Parent Product",
                  item: state.products.parent,
                  tone: "green" as const,
                },
                {
                  label: `Variant of ${state.products.parent.name}`,
                  item: state.products.variant,
                  tone: state.step2.glitch_active ? ("orange" as const) : ("green" as const),
                },
                {
                  label: "Source (Unrelated)",
                  item: state.products.source,
                  tone: "slate" as const,
                },
              ].map((card) => (
                <div key={card.item.code} className="card-soft rounded-2xl p-4">
                  <p className="text-[10px] font-bold uppercase tracking-wider text-[#5A5854]">
                    {card.label}
                  </p>
                  <div className="mt-1 flex items-baseline justify-between gap-2">
                    <span className="text-base font-extrabold text-[#1A1A1C]">
                      {card.item.name}
                    </span>
                    <StatusBadge tone={card.tone}>
                      {formatINR(card.item.current_price_paise)}/{card.item.unit}
                    </StatusBadge>
                  </div>
                </div>
              ))}
            </section>

            {/* STEP 1 - Company sets price */}
            <section className="card-soft rounded-3xl p-5 sm:p-6">
              <div className="flex items-start gap-3">
                <StepBadge num={1} done={state.step1.done} unlocked />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="font-display text-lg font-black text-[#1A1A1C]">
                      Company sets price
                    </h2>
                    {state.step1.done && (
                      <StatusBadge tone="green">
                        Approved {formatINR(state.step1.approved_price_paise)}/{state.products.parent.unit}
                      </StatusBadge>
                    )}
                  </div>
                  <p className="mt-1 text-xs font-medium text-[#5A5854]">
                    Approve {state.products.parent.name}&apos;s price. {state.products.variant.name} is a variant and must match it.
                  </p>

                  <form onSubmit={handleStep1} className="mt-4 flex flex-col gap-2.5 sm:flex-row sm:items-center">
                    <label className="sr-only" htmlFor="live-apple-price">
                      {state.products.parent.name} price in rupees
                    </label>
                    <input
                      id="live-apple-price"
                      type="text"
                      inputMode="decimal"
                      value={priceInput}
                      disabled={state.step2.glitch_active || busy !== null}
                      onChange={(e) => setPriceInput(e.target.value)}
                      placeholder="150"
                      className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3.5 py-2.5 font-mono text-sm font-bold text-[#1A1A1C] sm:w-44"
                    />
                    <BubbleButton
                      type="submit"
                      disabled={state.step2.glitch_active || busy !== null}
                      className="rounded-xl bg-[#059669] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#047857] disabled:opacity-45"
                    >
                      {busy === "step1" ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}
                      Approve &amp; Save
                    </BubbleButton>
                  </form>

                  {state.step1.done && (
                    <p className="mt-2.5 text-[11px] font-medium text-[#5A5854]">
                      Saved by {state.step1.approved_by || "Manager"} · {formatDateTime(state.step1.approved_at)}
                    </p>
                  )}
                </div>
              </div>
            </section>

            {/* STEP 2 - List Shimla Apple */}
            <section
              className={`card-soft rounded-3xl p-5 sm:p-6 transition ${
                state.step2.unlocked ? "opacity-100" : "opacity-55"
              }`}
            >
              <div className="flex items-start gap-3">
                <StepBadge num={2} done={state.step2.done} unlocked={state.step2.unlocked} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="font-display text-lg font-black text-[#1A1A1C]">
                      List {state.products.variant.name}
                    </h2>
                    {state.step2.done && (
                      <StatusBadge tone={state.step2.glitch_active ? "orange" : "green"}>
                        {state.step2.glitch_active
                          ? `Shop: ${formatINR(state.step2.shop_price_paise)}/${state.products.variant.unit}`
                          : `Restored: ${formatINR(state.step2.shop_price_paise)}/${state.products.variant.unit}`}
                      </StatusBadge>
                    )}
                  </div>

                  <p className="mt-1 text-sm font-bold text-[#1A1A1C]">
                    Expected price:{" "}
                    <span className="font-mono text-[#046C4E]">
                      {formatINR(state.step2.expected_price_paise ?? state.products.parent.current_price_paise)}
                    </span>{" "}
                    (from {state.products.parent.name})
                  </p>
                  <p className="mt-0.5 text-xs font-medium text-[#5A5854]">
                    Simulated backend glitch wrongly saves {state.products.source.name}&apos;s{" "}
                    <span className="font-mono font-bold">
                      {formatINR(state.products.source.current_price_paise)}
                    </span>{" "}
                    onto {state.products.variant.name}. Normal shop price becomes{" "}
                    <span className="font-mono font-bold text-[#1A1A1C]">
                      {formatINR(state.step2.done ? state.step2.shop_price_paise : state.products.source.current_price_paise)}
                    </span>
                    .
                  </p>

                  <div className="mt-4 flex flex-wrap items-center gap-2.5">
                    <BubbleButton
                      type="button"
                      disabled={!state.step2.unlocked || state.step2.done || busy !== null}
                      onClick={() => void handleStep2Glitch()}
                      className="rounded-xl bg-[#FF4F17] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#E6420F] disabled:opacity-45"
                    >
                      {busy === "step2" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Zap className="h-4 w-4" />}
                      List with backend glitch
                    </BubbleButton>
                    <Link
                      to="/shop"
                      className="inline-flex items-center gap-1.5 rounded-xl border border-[#1A1A1C]/15 bg-[#FBFAF8] px-4 py-2.5 text-xs font-bold text-[#1A1A1C]"
                    >
                      <ShoppingBag className="h-3.5 w-3.5" />
                      View Shop
                    </Link>
                  </div>

                  {state.step2.alert && (
                    <div
                      role="alert"
                      className="mt-4 rounded-2xl border-2 border-[#FF4F17] bg-[#FFF0EB] p-4"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <StatusBadge tone="orange" icon={<Radar className="h-3 w-3" />}>
                          {state.step2.alert.badge_label}
                        </StatusBadge>
                        {state.step2.alert.ai_cached && (
                          <StatusBadge tone="amber" icon={<Database className="h-3 w-3" />}>
                            Cached
                          </StatusBadge>
                        )}
                      </div>
                      <p className="mt-2 text-base font-black text-[#C83509] sm:text-lg">
                        {state.step2.alert.message}
                      </p>
                      {state.step2.alert.explanation && (
                        <p className="mt-1 text-xs font-medium text-[#1A1A1C]">
                          {state.step2.alert.explanation}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </section>

            {/* STEP 3 - Customer buys */}
            <section
              className={`card-soft rounded-3xl p-5 sm:p-6 transition ${
                state.step3.unlocked ? "opacity-100" : "opacity-55"
              }`}
            >
              <div className="flex items-start gap-3">
                <StepBadge num={3} done={state.step3.fixed} unlocked={state.step3.unlocked} />
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="font-display text-lg font-black text-[#1A1A1C]">
                      Customer buys
                    </h2>
                    <StatusBadge tone={state.step3.order_count > 0 ? "orange" : "slate"}>
                      {state.step3.order_count} order{state.step3.order_count === 1 ? "" : "s"}
                    </StatusBadge>
                  </div>
                  <p className="mt-1 text-xs font-medium text-[#5A5854]">
                    Uses real checkout at the live shop price. Orders for {state.products.variant.name} placed in{" "}
                    <Link to="/shop" className="font-bold underline">
                      /shop
                    </Link>{" "}
                    count automatically too.
                  </p>

                  <form onSubmit={handleStep3Buy} className="mt-4 grid gap-2.5 sm:grid-cols-3">
                    <input
                      type="text"
                      placeholder="Customer name"
                      aria-label="Customer name"
                      value={customerName}
                      disabled={!state.step3.unlocked || state.step3.fixed || busy !== null}
                      onChange={(e) => setCustomerName(e.target.value)}
                      className="rounded-xl border border-[#1A1A1C]/15 bg-white px-3.5 py-2.5 text-sm text-[#1A1A1C]"
                    />
                    <input
                      type="text"
                      inputMode="decimal"
                      placeholder="Qty (kg)"
                      aria-label="Quantity in kg"
                      value={qtyInput}
                      disabled={!state.step3.unlocked || state.step3.fixed || busy !== null}
                      onChange={(e) => setQtyInput(e.target.value)}
                      className="rounded-xl border border-[#1A1A1C]/15 bg-white px-3.5 py-2.5 font-mono text-sm text-[#1A1A1C]"
                    />
                    <BubbleButton
                      type="submit"
                      disabled={!state.step3.unlocked || state.step3.fixed || busy !== null}
                      className="rounded-xl bg-[#1A1A1C] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#333] disabled:opacity-45"
                    >
                      {busy === "buy" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShoppingBag className="h-4 w-4" />}
                      Pay
                    </BubbleButton>
                  </form>

                  {state.step3.orders.length > 0 && (
                    <ul className="mt-4 space-y-2">
                      {state.step3.orders.map((ord) => (
                        <li
                          key={ord.order_id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-2xl border border-[#1A1A1C]/10 bg-white px-4 py-2.5 text-xs"
                        >
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="font-mono font-extrabold text-[#1A1A1C]">
                              {ord.order_number}
                            </span>
                            <span className="font-semibold text-[#1A1A1C]">{ord.customer_name}</span>
                            <span className="text-[#5A5854]">
                              {formatQty(ord.quantity_milli, ord.unit)} @ {formatINR(ord.unit_price_paise)}
                            </span>
                          </div>
                          <span className="font-mono font-extrabold text-[#C83509]">
                            Paid {formatINR(ord.paid_paise)}
                          </span>
                        </li>
                      ))}
                    </ul>
                  )}

                  <div className="mt-4 flex flex-wrap items-center gap-2.5">
                    <BubbleButton
                      type="button"
                      disabled={!state.step3.unlocked || state.step3.fixed || busy !== null}
                      onClick={() => void handleFixPrice()}
                      className="rounded-xl bg-[#059669] px-5 py-2.5 text-sm font-bold text-white hover:bg-[#047857] disabled:opacity-45"
                    >
                      {busy === "fix" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Undo2 className="h-4 w-4" />}
                      Fix Price (restore {formatINR(state.step1.approved_price_paise ?? state.products.parent.current_price_paise)})
                    </BubbleButton>
                    {state.step3.fixed && (
                      <StatusBadge tone="green">
                        Restored to {formatINR(state.products.variant.current_price_paise)}
                      </StatusBadge>
                    )}
                  </div>
                </div>
              </div>
            </section>

            {/* STEP 4 - Refund */}
            <section
              className={`card-soft rounded-3xl p-5 sm:p-6 transition ${
                state.step4.unlocked ? "opacity-100" : "opacity-55"
              }`}
            >
              <div className="flex items-start gap-3">
                <StepBadge num={4} done={isRefundCompleted} unlocked={state.step4.unlocked} />
                <div className="min-w-0 flex-1 space-y-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <h2 className="font-display text-lg font-black text-[#1A1A1C]">
                      Refund
                    </h2>
                    {plan?.audit_verdict && (
                      <StatusBadge
                        tone={
                          plan.audit_verdict === "PASS"
                            ? "green"
                            : plan.audit_verdict === "REJECT"
                            ? "orange"
                            : "amber"
                        }
                      >
                        Audit: {plan.audit_verdict}
                      </StatusBadge>
                    )}
                  </div>

                  {!state.step4.unlocked ? (
                    <p className="text-xs font-medium text-[#5A5854]">
                      Unlocks automatically after you press Fix Price in Step 3.
                    </p>
                  ) : !hasAffected ? (
                    <div className="rounded-2xl border border-[#D97706]/35 bg-[#FEF4E2] p-4 text-sm font-bold text-[#9A5204]">
                      No customers affected yet.
                    </div>
                  ) : (
                    <>
                      <div className="overflow-x-auto rounded-2xl border border-[#1A1A1C]/10 bg-white">
                        <table className="w-full min-w-[560px] text-left text-xs sm:text-sm">
                          <thead className="border-b border-[#1A1A1C]/10 bg-[#ECE9E2]/60 text-[11px] uppercase tracking-wider text-[#5A5854]">
                            <tr>
                              <th className="px-4 py-3">Customer</th>
                              <th className="px-3 py-3">Qty</th>
                              <th className="px-3 py-3">Paid</th>
                              <th className="px-3 py-3">Correct</th>
                              <th className="px-3 py-3">Already refunded</th>
                              <th className="px-4 py-3 text-right">Refund</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-[#1A1A1C]/10">
                            {state.step4.rows.map((row) => (
                              <tr key={row.plan_line_id}>
                                <td className="px-4 py-3 font-bold text-[#1A1A1C]">
                                  {row.customer_name}
                                  <span className="ml-2 font-mono text-[10px] font-medium text-[#5A5854]">
                                    {row.order_number}
                                  </span>
                                </td>
                                <td className="px-3 py-3 font-mono text-[#1A1A1C]">
                                  {formatQty(row.quantity_milli, row.unit)}
                                </td>
                                <td className="px-3 py-3 font-mono text-[#1A1A1C]">
                                  {formatINR(row.paid_paise)}
                                </td>
                                <td className="px-3 py-3 font-mono text-[#1A1A1C]">
                                  {formatINR(row.correct_total_paise)}
                                </td>
                                <td className="px-3 py-3 font-mono text-[#5A5854]">
                                  {formatINR(row.already_refunded_paise)}
                                </td>
                                <td className="px-4 py-3 text-right font-mono font-extrabold text-[#C83509]">
                                  {formatINR(row.refund_paise)}
                                </td>
                              </tr>
                            ))}
                          </tbody>
                          <tfoot className="border-t-2 border-[#1A1A1C]/15 bg-[#ECE9E2]/60 font-mono text-xs sm:text-sm font-black">
                            <tr>
                              <td className="px-4 py-3 font-sans text-[#1A1A1C]" colSpan={2}>
                                Total
                              </td>
                              <td className="px-3 py-3 text-[#1A1A1C]">
                                {formatINR(state.step4.total_paid_paise)}
                              </td>
                              <td className="px-3 py-3 text-[#1A1A1C]">
                                {formatINR(state.step4.total_correct_paise)}
                              </td>
                              <td className="px-3 py-3 text-[#5A5854]">
                                {formatINR(state.step4.total_already_refunded_paise)}
                              </td>
                              <td className="px-4 py-3 text-right text-[#FF4F17]">
                                {formatINR(state.step4.total_refund_paise)}
                              </td>
                            </tr>
                          </tfoot>
                        </table>
                      </div>

                      <p className="rounded-xl bg-[#ECE9E2]/70 px-3.5 py-2 font-mono text-xs font-semibold text-[#1A1A1C]">
                        {state.step4.formula}
                      </p>

                      {/* Audit summary */}
                      {plan && (
                        <div className="space-y-2 rounded-2xl border border-[#1A1A1C]/10 bg-white p-4">
                          <div className="flex flex-wrap items-center justify-between gap-2">
                            <span className="inline-flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider text-[#5A5854]">
                              <ShieldCheck className="h-4 w-4 text-[#059669]" />
                              Dual Audit
                            </span>
                            {!isRefundCompleted && (
                              <button
                                type="button"
                                disabled={busy !== null}
                                onClick={() => void handleAudit()}
                                className="rounded-full border border-[#1A1A1C]/15 px-3 py-1 text-xs font-bold text-[#1A1A1C]"
                              >
                                {busy === "audit" ? "Auditing..." : "Re-run Audit"}
                              </button>
                            )}
                          </div>
                          <div className="grid grid-cols-2 gap-3 text-xs">
                            <div>
                              <p className="text-[#5A5854]">Code Math</p>
                              <p className={`font-mono font-extrabold ${plan.audit_code_verdict === "PASS" ? "text-[#046C4E]" : "text-[#C83509]"}`}>
                                {plan.audit_code_verdict || "PENDING"} · {formatINR(plan.audit_recomputed_total_paise)}
                              </p>
                            </div>
                            <div>
                              <p className="text-[#5A5854]">AI Check</p>
                              <p className="font-mono font-extrabold text-[#1A1A1C]">
                                {plan.audit_llm_verdict || "PENDING"}
                                {plan.audit_llm_cached ? " (cached)" : ""}
                              </p>
                            </div>
                          </div>
                          {plan.audit_llm_challenges && plan.audit_llm_challenges.length > 0 && (
                            <ul className="space-y-1 text-xs text-[#5A5854]">
                              {plan.audit_llm_challenges.map((c, i) => (
                                <li key={i}>• {c}</li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}

                      {/* Approve -> Refund -> Receipt */}
                      {isRefundCompleted ? (
                        <div className="space-y-3 rounded-2xl border border-[#059669]/35 bg-[#E7F7F0] p-4">
                          <p className="flex items-center gap-2 text-sm font-black text-[#046C4E]">
                            <CheckCircle2 className="h-5 w-5" />
                            Refund receipt · {formatINR(state.step4.total_refund_paise)} returned
                          </p>
                          <div className="space-y-2">
                            {state.step4.receipts.map((rec) => (
                              <div
                                key={rec.payout_id}
                                className="flex flex-wrap items-center justify-between gap-2 rounded-xl bg-white px-3.5 py-2.5 text-xs"
                              >
                                <div>
                                  <span className="font-bold text-[#1A1A1C]">{rec.customer_name}</span>
                                  <span className="ml-2 font-mono text-[#5A5854]">{rec.order_number}</span>
                                  <span className="ml-2 text-[#5A5854]">
                                    {formatDateTime(rec.executed_at)}
                                  </span>
                                </div>
                                <div className="flex items-center gap-3">
                                  <span className="font-mono font-extrabold text-[#046C4E]">
                                    +{formatINR(rec.amount_paise)}
                                  </span>
                                  {rec.customer_me_path && (
                                    <Link
                                      to={rec.customer_me_path}
                                      className="inline-flex items-center gap-1 rounded-full bg-[#E7F7F0] px-2.5 py-1 font-bold text-[#046C4E]"
                                    >
                                      Notice
                                      <ExternalLink className="h-3 w-3" />
                                    </Link>
                                  )}
                                </div>
                              </div>
                            ))}
                          </div>
                        </div>
                      ) : canRefund ? (
                        <div className="space-y-3">
                          <div className="rounded-xl bg-[#E7F7F0] px-3.5 py-2 text-xs font-bold text-[#046C4E]">
                            Approved by manager · #{plan?.approved_plan_hash?.slice(0, 8)}
                          </div>
                          <BubbleButton
                            type="button"
                            disabled={busy !== null}
                            onClick={() => void handleRefund()}
                            className="w-full rounded-2xl bg-[#059669] px-6 py-4 text-base font-black text-white shadow-lg shadow-[#059669]/30 hover:bg-[#047857]"
                          >
                            {busy === "refund" ? (
                              <Loader2 className="h-5 w-5 animate-spin" />
                            ) : (
                              <Send className="h-5 w-5" />
                            )}
                            Refund {formatINR(state.step4.total_refund_paise)}
                          </BubbleButton>
                        </div>
                      ) : (
                        <HoldToApprove
                          amountPaise={state.step4.total_refund_paise}
                          planHash={plan?.plan_hash || ""}
                          disabled={!canApprove}
                          busy={busy === "approve"}
                          onConfirm={() => void handleApprove()}
                        />
                      )}
                    </>
                  )}
                </div>
              </div>
            </section>
          </div>
        ) : null}
      </main>
    </AppShell>
  );
}
