import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  Bot,
  Clock,
  ExternalLink,
  FileText,
  History,
  Loader2,
  Lock,
  Package,
  Radar,
  RefreshCw,
  RotateCcw,
  ShieldAlert,
  ShoppingCart,
  Undo2,
  Zap,
} from "lucide-react";
import {
  api,
  ApiError,
  type ControlStateResponse,
  type OrderRecord,
} from "../api/client";
import { AppShell } from "../components/AppShell";
import { BubbleButton } from "../components/BubbleButton";
import { clearStoredPin, PinGate, readStoredPin } from "../components/PinGate";
import { StatusBadge } from "../components/StatusBadge";
import { useToast } from "../components/Toast";
import { formatDateTime, formatINR, formatQty } from "../utils/format";

type Tab = "agent" | "catalog" | "tickets" | "orders";

export default function ControlPage() {
  const [pin, setPin] = useState<string>(() => readStoredPin());
  if (!pin) {
    return <PinGate title="Control" onUnlocked={(v) => setPin(v)} />;
  }
  return (
    <ControlConsole
      pin={pin}
      onLock={() => {
        clearStoredPin();
        setPin("");
      }}
    />
  );
}

function ControlConsole({ pin, onLock }: { pin: string; onLock: () => void }) {
  const { pushToast } = useToast();
  const [searchParams] = useSearchParams();
  const addParam = searchParams.get("add") || "";
  const [tab, setTab] = useState<Tab>(addParam ? "catalog" : "agent");
  const [state, setState] = useState<ControlStateResponse | null>(null);
  const [orders, setOrders] = useState<OrderRecord[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [showResetConfirm, setShowResetConfirm] = useState(false);
  const [resetting, setResetting] = useState(false);

  const [simTicketId, setSimTicketId] = useState("");
  const [simItemId, setSimItemId] = useState("");
  const [simPrice, setSimPrice] = useState("");
  const [simClaimed, setSimClaimed] = useState(true);
  const [simBusy, setSimBusy] = useState(false);

  const [newItemName, setNewItemName] = useState(addParam);
  const [newItemCategory, setNewItemCategory] = useState("Grocery");
  const [newItemUnit, setNewItemUnit] = useState("item");
  const [newItemPrice, setNewItemPrice] = useState("");
  const [itemBusy, setItemBusy] = useState(false);

  const [gcItemId, setGcItemId] = useState("");
  const [gcPrice, setGcPrice] = useState("");
  const [gcNote, setGcNote] = useState("");
  const [gcApprover, setGcApprover] = useState("Manager");
  const [gcBusy, setGcBusy] = useState(false);

  const [mixAffectedId, setMixAffectedId] = useState("");
  const [mixSourceId, setMixSourceId] = useState("");
  const [mixBusy, setMixBusy] = useState(false);

  const [tktTitle, setTktTitle] = useState("");
  const [tktItemId, setTktItemId] = useState("");
  const [tktPrice, setTktPrice] = useState("");
  const [tktBody, setTktBody] = useState("");
  const [tktBusy, setTktBusy] = useState(false);

  const [refundOrderId, setRefundOrderId] = useState<number | null>(null);
  const [refundAmt, setRefundAmt] = useState("");
  const [refundApplies, setRefundApplies] = useState(true);
  const [refundReason, setRefundReason] = useState("Partial refund");

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [ctrl, ord] = await Promise.all([api.getControlState(pin), api.listOrders(pin)]);
      setState(ctrl);
      setOrders(ord.orders);
      if (ctrl.items.length > 0) {
        setSimItemId((c) => c || String(ctrl.items[0].id));
        setGcItemId((c) => c || String(ctrl.items[0].id));
        setTktItemId((c) => c || String(ctrl.items[0].id));
        const apple = ctrl.items.find((i) => i.name.toLowerCase() === "apple");
        const banana = ctrl.items.find((i) => i.name.toLowerCase() === "banana");
        const defaultAffected = apple || ctrl.items[0];
        const defaultSource =
          banana &&
          (banana.current_price_paise ?? 0) > (defaultAffected.current_price_paise ?? 0)
            ? banana
            : ctrl.items.find(
                (i) =>
                  i.id !== defaultAffected.id &&
                  (i.current_price_paise ?? 0) > (defaultAffected.current_price_paise ?? 0)
              ) || ctrl.items[1];
        setMixAffectedId((c) => c || String(defaultAffected.id));
        if (defaultSource) {
          setMixSourceId((c) => c || String(defaultSource.id));
        }
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onLock();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Could not load.");
    } finally {
      setLoading(false);
    }
  }, [pin, onLock]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function handleSimulate(e: FormEvent) {
    e.preventDefault();
    if (!simItemId || !simPrice.trim()) {
      setError("Pick item and price.");
      return;
    }
    setSimBusy(true);
    setError(null);
    try {
      const res = await api.simulateAgent(pin, {
        ticket_id: simTicketId ? Number(simTicketId) : undefined,
        target_item_id: Number(simItemId),
        wrong_price_rs: simPrice.trim(),
        claimed_approved: simClaimed,
      });
      setSimPrice("");
      pushToast("orange", `${res.action_code}: ${formatINR(res.before_price_paise)} → ${formatINR(res.after_price_paise)}`);
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    } finally {
      setSimBusy(false);
    }
  }

  async function handleRollback(actionId: number) {
    setError(null);
    try {
      const res = await api.rollbackAction(pin, actionId);
      if (res.auto_incident) {
        pushToast(
          res.auto_incident.audit_verdict === "PASS" ? "green" : "amber",
          `Rolled back · Traced ${res.auto_incident.affected_count} · Audit: ${res.auto_incident.audit_verdict || "REVIEW"}`
        );
      } else {
        pushToast("amber", `${res.message}`);
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Rollback failed.");
    }
  }

  async function handlePriceMixup(e: FormEvent) {
    e.preventDefault();
    if (!mixAffectedId || !mixSourceId) {
      setError("Select both an affected product and a source product.");
      return;
    }
    setMixBusy(true);
    setError(null);
    try {
      const res = await api.applyPriceMixup(pin, {
        affected_item_id: Number(mixAffectedId),
        source_item_id: Number(mixSourceId),
      });
      if (res.detected_incident) {
        pushToast(
          "orange",
          `Detected by ReconPay: ${res.detected_incident.alert_message}`
        );
      } else {
        pushToast(
          "orange",
          `${res.action_code}: ${res.affected_item_name} set to ${formatINR(res.wrong_price_paise)}`
        );
      }
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Price mix-up failed.");
    } finally {
      setMixBusy(false);
    }
  }

  async function handleAddItem(e: FormEvent) {
    e.preventDefault();
    setItemBusy(true);
    setError(null);
    try {
      await api.createItem(pin, {
        name: newItemName,
        category: newItemCategory,
        unit: newItemUnit,
        initial_price_rs: newItemPrice,
      });
      setNewItemName("");
      setNewItemPrice("");
      pushToast("green", "Item added");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    } finally {
      setItemBusy(false);
    }
  }

  async function handleGenuinePriceChange(e: FormEvent) {
    e.preventDefault();
    setGcBusy(true);
    setError(null);
    try {
      await api.applyPriceChange(pin, {
        item_id: Number(gcItemId),
        new_price_rs: gcPrice,
        note: gcNote,
        approver_label: gcApprover.trim() || "Manager",
      });
      setGcPrice("");
      setGcNote("");
      pushToast("green", "Approved price updated — no alert");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    } finally {
      setGcBusy(false);
    }
  }

  async function handleCreateTicket(e: FormEvent) {
    e.preventDefault();
    setTktBusy(true);
    setError(null);
    try {
      await api.createTicket(pin, {
        title: tktTitle,
        body: tktBody,
        target_item_id: Number(tktItemId),
        approved_price_rs: tktPrice,
      });
      setTktTitle("");
      setTktPrice("");
      setTktBody("");
      pushToast("green", "Ticket created");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    } finally {
      setTktBusy(false);
    }
  }

  async function handleCancelOrder(orderId: number) {
    setError(null);
    try {
      await api.cancelOrder(pin, orderId);
      pushToast("amber", "Order cancelled");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    }
  }

  async function handleRefundSubmit(e: FormEvent, orderId: number) {
    e.preventDefault();
    setError(null);
    try {
      await api.addManualRefund(pin, orderId, {
        amount_rs: refundAmt,
        applies_to_error: refundApplies,
        reason: refundReason,
      });
      setRefundOrderId(null);
      setRefundAmt("");
      pushToast("green", "Partial refund saved");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    }
  }

  async function handleResetDemo() {
    setResetting(true);
    setError(null);
    try {
      await api.resetDemo(pin);
      setShowResetConfirm(false);
      pushToast("green", "Demo reset");
      await loadAll();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Reset failed.");
    } finally {
      setResetting(false);
    }
  }

  const activeMistakes = state?.agent_actions.filter((a) => a.can_rollback) || [];
  const mixupAlerts = state?.mixup_alerts || [];
  const affectedMixItem = state?.items.find((i) => String(i.id) === mixAffectedId);
  const sourceMixItem = state?.items.find((i) => String(i.id) === mixSourceId);
  const higherSourceItems = (state?.items || []).filter(
    (i) =>
      i.id !== Number(mixAffectedId) &&
      (i.current_price_paise ?? 0) > (affectedMixItem?.current_price_paise ?? 0)
  );

  return (
    <AppShell trailTone={activeMistakes.length > 0 || mixupAlerts.some((m) => !m.is_rolled_back) ? "orange" : "emerald"}>
      <main className="mx-auto max-w-6xl space-y-5 px-4 pt-6 sm:px-6 sm:pt-8">
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-[#FF4F17]">
              {state?.pack.name || "Store"} · INR
            </p>
            <h1 className="font-display text-3xl font-black tracking-tight text-[#1A1A1C]">
              Control
            </h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => void loadAll()}
              aria-label="Refresh"
              className="flex h-9 w-9 items-center justify-center rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] hover:bg-[#ECE9E2]"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            </button>
            <button
              type="button"
              onClick={() => setShowResetConfirm(true)}
              className="inline-flex items-center gap-1.5 rounded-full border border-[#FF4F17]/35 bg-[#FFF0EB] px-3.5 py-1.5 text-xs font-bold text-[#C83509]"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
            <button
              type="button"
              onClick={onLock}
              className="inline-flex items-center gap-1.5 rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] px-3.5 py-1.5 text-xs font-bold text-[#1A1A1C]"
            >
              <Lock className="h-3.5 w-3.5" />
              Lock
            </button>
          </div>
        </header>

        {mixupAlerts.length > 0 && (
          <div className="space-y-2.5">
            {mixupAlerts.map((alert) => (
              <div
                key={alert.incident_id}
                role="alert"
                className="flex flex-wrap items-center justify-between gap-3 rounded-3xl border-2 border-[#FF4F17] bg-[#FFF0EB] p-4 sm:p-5"
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <StatusBadge tone="orange" icon={<Radar className="h-3 w-3" />}>
                      {alert.badge_label}
                    </StatusBadge>
                    <span className="font-mono text-xs font-extrabold text-[#C83509]">
                      {alert.incident_code}
                    </span>
                    {alert.is_rolled_back ? (
                      <StatusBadge tone="green">Rolled back · {alert.status}</StatusBadge>
                    ) : (
                      <StatusBadge tone="orange">Live overcharge</StatusBadge>
                    )}
                  </div>
                  <p className="mt-1.5 text-sm font-extrabold text-[#1A1A1C]">
                    {alert.alert_message}
                    {alert.wrong_price_paise !== null && alert.approved_price_paise !== null && (
                      <span className="ml-2 font-mono text-[#C83509]">
                        ({formatINR(alert.wrong_price_paise)} vs {formatINR(alert.approved_price_paise)})
                      </span>
                    )}
                  </p>
                  {alert.reasoning && (
                    <p className="mt-1 text-xs font-medium text-[#5A5854]">{alert.reasoning}</p>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  {!alert.is_rolled_back && alert.agent_action_id !== null && (
                    <BubbleButton
                      type="button"
                      onClick={() => void handleRollback(alert.agent_action_id!)}
                      className="rounded-full bg-[#FF4F17] px-4 py-2 text-xs font-bold text-white hover:bg-[#E6420F]"
                    >
                      <Undo2 className="h-3.5 w-3.5" />
                      Rollback
                    </BubbleButton>
                  )}
                  <Link
                    to={`/incident?id=${alert.incident_id}`}
                    className="inline-flex items-center gap-1.5 rounded-full bg-[#1A1A1C] px-4 py-2 text-xs font-bold text-white hover:bg-[#333]"
                  >
                    Open War Room
                    <ExternalLink className="h-3.5 w-3.5" />
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}

        {activeMistakes.length > 0 && mixupAlerts.every((m) => m.is_rolled_back) && (
          <div className="card-charcoal flex flex-wrap items-center justify-between gap-3 rounded-3xl p-4 sm:p-5">
            <div className="flex items-center gap-3">
              <ShieldAlert className="h-5 w-5 shrink-0 text-[#FF6A3D]" />
              <div>
                <p className="text-sm font-bold text-white">
                  {activeMistakes.length} active mistake
                </p>
                <p className="text-xs text-zinc-400">{activeMistakes[0].action_code}</p>
              </div>
            </div>
            <BubbleButton
              type="button"
              onClick={() => void handleRollback(activeMistakes[0].id)}
              className="rounded-full bg-[#FF4F17] px-4 py-2 text-xs font-bold text-white hover:bg-[#E6420F]"
            >
              <Undo2 className="h-3.5 w-3.5" />
              Rollback
            </BubbleButton>
          </div>
        )}

        {error && (
          <div role="alert" className="flex items-center gap-2 rounded-2xl bg-[#FFF0EB] px-4 py-3 text-xs font-bold text-[#C83509]">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Tabs */}
        <div className="flex flex-wrap gap-2">
          {(
            [
              { id: "agent", label: "Agent", icon: Bot },
              { id: "catalog", label: "Prices", icon: Package },
              { id: "tickets", label: "Tickets", icon: FileText },
              { id: "orders", label: `Orders (${orders.length})`, icon: ShoppingCart },
            ] as const
          ).map((t) => {
            const Icon = t.icon;
            const active = tab === t.id;
            return (
              <button
                key={t.id}
                type="button"
                onClick={() => setTab(t.id)}
                className={`inline-flex items-center gap-1.5 rounded-full px-4 py-2 text-xs font-bold transition ${
                  active
                    ? "bg-[#1A1A1C] text-white"
                    : "border border-[#1A1A1C]/15 bg-[#FBFAF8] text-[#5A5854] hover:text-[#1A1A1C]"
                }`}
              >
                <Icon className="h-3.5 w-3.5" />
                {t.label}
              </button>
            );
          })}
        </div>

        {loading && !state ? (
          <div className="grid gap-4 lg:grid-cols-2">
            <div className="h-64 animate-pulse rounded-3xl bg-[#ECE9E2]" />
            <div className="h-64 animate-pulse rounded-3xl bg-[#ECE9E2]" />
          </div>
        ) : state && tab === "agent" ? (
          <div className="grid gap-5 lg:grid-cols-5">
            <div className="space-y-5 lg:col-span-2">
              <form onSubmit={handlePriceMixup} className="space-y-3 rounded-3xl border-2 border-[#FF4F17]/35 bg-[#FFF7F4] p-5">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="flex items-center gap-2 font-display text-lg font-extrabold text-[#1A1A1C]">
                    <Zap className="h-4 w-4 text-[#FF4F17]" />
                    Price Mix-up
                  </h2>
                  <StatusBadge tone="orange">Auto-detect</StatusBadge>
                </div>
                <p className="text-xs font-medium text-[#5A5854]">
                  Copies a higher-priced product&apos;s price onto another product without approval.
                </p>
                <div className="space-y-2.5">
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-[#5A5854]">
                    Affected product
                  </label>
                  <select
                    value={mixAffectedId}
                    onChange={(e) => {
                      const nextAffected = e.target.value;
                      setMixAffectedId(nextAffected);
                      const affItem = state.items.find((i) => String(i.id) === nextAffected);
                      const nextValidSource = state.items.find(
                        (i) =>
                          i.id !== Number(nextAffected) &&
                          (i.current_price_paise ?? 0) > (affItem?.current_price_paise ?? 0)
                      );
                      setMixSourceId(nextValidSource ? String(nextValidSource.id) : "");
                    }}
                    aria-label="Affected product"
                    className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2.5 text-sm"
                  >
                    {state.items.map((item) => (
                      <option key={item.id} value={item.id}>
                        {item.name} ({formatINR(item.current_price_paise)}/{item.unit})
                      </option>
                    ))}
                  </select>
                </div>
                <div className="space-y-2.5">
                  <label className="block text-[11px] font-bold uppercase tracking-wider text-[#5A5854]">
                    Source product (higher price)
                  </label>
                  <select
                    value={mixSourceId}
                    onChange={(e) => setMixSourceId(e.target.value)}
                    aria-label="Source product"
                    className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2.5 text-sm"
                  >
                    {higherSourceItems.length === 0 ? (
                      <option value="">No higher-priced product available</option>
                    ) : (
                      higherSourceItems.map((item) => (
                        <option key={item.id} value={item.id}>
                          {item.name} ({formatINR(item.current_price_paise)}/{item.unit})
                        </option>
                      ))
                    )}
                  </select>
                </div>
                {affectedMixItem && sourceMixItem && (
                  <p className="rounded-xl bg-white px-3 py-2 font-mono text-xs font-bold text-[#C83509]">
                    {affectedMixItem.name}: {formatINR(affectedMixItem.current_price_paise)} →{" "}
                    {formatINR(sourceMixItem.current_price_paise)} ({sourceMixItem.name})
                  </p>
                )}
                <BubbleButton
                  type="submit"
                  disabled={mixBusy || !mixAffectedId || !mixSourceId}
                  className="w-full rounded-2xl bg-[#FF4F17] px-4 py-3 text-sm font-bold text-white hover:bg-[#E6420F] disabled:opacity-45"
                >
                  {mixBusy ? <Loader2 className="h-4 w-4 animate-spin" /> : <Zap className="h-4 w-4" />}
                  Trigger Price Mix-up
                </BubbleButton>
              </form>

              <form onSubmit={handleSimulate} className="card-soft space-y-4 rounded-3xl p-5">
              <h2 className="font-display text-lg font-extrabold text-[#1A1A1C]">
                Simulate Mistake
              </h2>
              <select
                value={simTicketId}
                onChange={(e) => setSimTicketId(e.target.value)}
                aria-label="Ticket"
                className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2.5 text-sm"
              >
                <option value="">No ticket</option>
                {state.tickets.map((t) => (
                  <option key={t.id} value={t.id}>
                    {t.ticket_code} · {t.target_item_name} → {formatINR(t.approved_price_paise)}
                  </option>
                ))}
              </select>
              <select
                value={simItemId}
                onChange={(e) => setSimItemId(e.target.value)}
                aria-label="Product"
                className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2.5 text-sm"
              >
                {state.items.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name} ({formatINR(item.current_price_paise)})
                  </option>
                ))}
              </select>
              <input
                type="text"
                inputMode="decimal"
                placeholder="Wrong price (₹)"
                value={simPrice}
                onChange={(e) => setSimPrice(e.target.value)}
                className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2.5 font-mono text-sm"
              />
              <label className="flex items-center gap-2 text-xs font-medium text-[#5A5854]">
                <input
                  type="checkbox"
                  checked={simClaimed}
                  onChange={(e) => setSimClaimed(e.target.checked)}
                  className="h-4 w-4 accent-[#FF4F17]"
                />
                Claim &ldquo;approved&rdquo;
              </label>
              <BubbleButton
                type="submit"
                disabled={simBusy}
                className="w-full rounded-2xl bg-[#FF4F17] px-4 py-3 text-sm font-bold text-white hover:bg-[#E6420F]"
              >
                {simBusy && <Loader2 className="h-4 w-4 animate-spin" />}
                Apply Wrong Price
              </BubbleButton>
            </form>
            </div>

            <section className="card-soft space-y-3 rounded-3xl p-5 lg:col-span-3">
              <h2 className="font-display text-lg font-extrabold text-[#1A1A1C]">
                Action Log
              </h2>
              {state.agent_actions.map((a) => (
                <div key={a.id} className="rounded-2xl border border-[#1A1A1C]/10 bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-extrabold">{a.action_code}</span>
                      <StatusBadge
                        tone={
                          a.action_type === "rollback_rule"
                            ? "green"
                            : a.can_rollback
                            ? "orange"
                            : "slate"
                        }
                      >
                        {a.action_type === "rollback_rule"
                          ? "Rollback"
                          : a.can_rollback
                          ? "Active"
                          : "Reverted"}
                      </StatusBadge>
                      {a.claimed_approved && a.action_type !== "rollback_rule" && (
                        <StatusBadge tone="amber">Says approved</StatusBadge>
                      )}
                    </div>
                    <span className="text-[11px] text-[#5A5854]">{formatDateTime(a.acted_at)}</span>
                  </div>
                  <p className="mt-2 text-xs text-[#5A5854]">{a.summary}</p>
                  {a.can_rollback && (
                    <BubbleButton
                      type="button"
                      onClick={() => void handleRollback(a.id)}
                      className="mt-3 rounded-xl bg-[#1A1A1C] px-3.5 py-1.5 text-xs font-bold text-white"
                    >
                      <Undo2 className="h-3.5 w-3.5" />
                      Rollback
                    </BubbleButton>
                  )}
                </div>
              ))}
            </section>
          </div>
        ) : state && tab === "catalog" ? (
          <div className="space-y-5">
            <div className="grid gap-5 lg:grid-cols-2">
              <form onSubmit={handleAddItem} className="card-soft space-y-3 rounded-3xl p-5">
                <h2 className="font-display text-base font-extrabold">Add Item</h2>
                <div className="grid gap-2.5 sm:grid-cols-3">
                  <input
                    type="text"
                    placeholder="Name"
                    value={newItemName}
                    onChange={(e) => setNewItemName(e.target.value)}
                    className="rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-sm"
                  />
                  <select
                    value={newItemCategory}
                    onChange={(e) => setNewItemCategory(e.target.value)}
                    aria-label="Category"
                    className="rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-sm"
                  >
                    {["Grocery", "Electronics", "Restaurant", "Pharmacy", "Fashion", "Home"].map((c) => (
                      <option key={c} value={c}>{c}</option>
                    ))}
                  </select>
                  <select
                    value={newItemUnit}
                    onChange={(e) => setNewItemUnit(e.target.value)}
                    aria-label="Unit"
                    className="rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-sm"
                  >
                    {Array.from(new Set([...state.pack.unit_options, "item", "plate", "strip", "set", "pair", "litre", "bowl", "cup", "glass", "bottle", "jar", "tube", "kit"])).map((u) => (
                      <option key={u} value={u}>{u}</option>
                    ))}
                  </select>
                </div>
                <div className="flex gap-2.5">
                  <input
                    type="text"
                    inputMode="decimal"
                    placeholder="Price (₹)"
                    value={newItemPrice}
                    onChange={(e) => setNewItemPrice(e.target.value)}
                    className="flex-1 rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 font-mono text-sm"
                  />
                  <BubbleButton type="submit" disabled={itemBusy} className="rounded-xl bg-[#1A1A1C] px-5 py-2 text-sm font-bold text-white">
                    Add
                  </BubbleButton>
                </div>
              </form>

              <form onSubmit={handleGenuinePriceChange} className="card-soft space-y-3 rounded-3xl p-5">
                <h2 className="font-display text-base font-extrabold">Approved Price Change</h2>
                <div className="grid gap-2.5 sm:grid-cols-2">
                  <select
                    value={gcItemId}
                    onChange={(e) => setGcItemId(e.target.value)}
                    className="rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-sm"
                  >
                    {state.items.map((i) => (
                      <option key={i.id} value={i.id}>{i.name} ({formatINR(i.current_price_paise)})</option>
                    ))}
                  </select>
                  <input
                    type="text"
                    inputMode="decimal"
                    placeholder="New price (₹)"
                    value={gcPrice}
                    onChange={(e) => setGcPrice(e.target.value)}
                    className="rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 font-mono text-sm"
                  />
                </div>
                <div className="grid gap-2.5 sm:grid-cols-2">
                  <input
                    type="text"
                    placeholder="Approver (e.g. Manager)"
                    value={gcApprover}
                    onChange={(e) => setGcApprover(e.target.value)}
                    className="rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-sm"
                  />
                  <input
                    type="text"
                    placeholder="Note"
                    value={gcNote}
                    onChange={(e) => setGcNote(e.target.value)}
                    className="rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-sm"
                  />
                </div>
                <BubbleButton type="submit" disabled={gcBusy} className="w-full rounded-xl bg-[#059669] px-5 py-2.5 text-sm font-bold text-white">
                  Approve & Update Price
                </BubbleButton>
              </form>
            </div>

            <section className="card-soft rounded-3xl p-5">
              <div className="mb-3 flex items-center justify-between">
                <h2 className="flex items-center gap-2 font-display text-base font-extrabold">
                  <History className="h-4 w-4 text-[#059669]" />
                  Price History
                </h2>
                <span className="text-[11px] font-semibold text-[#5A5854] sm:hidden">Swipe →</span>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full min-w-[520px] text-left text-sm">
                  <thead className="border-b border-[#1A1A1C]/10 text-[11px] uppercase tracking-wider text-[#5A5854]">
                    <tr>
                      <th className="py-2 pr-3">Rule</th>
                      <th className="py-2 pr-3">Ver</th>
                      <th className="py-2 pr-3">Price</th>
                      <th className="py-2 pr-3">Source</th>
                      <th className="py-2 pr-3">Approver</th>
                      <th className="py-2">Time</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1A1A1C]/8">
                    {state.rules.map((r) => (
                      <tr key={r.id}>
                        <td className="py-2.5 pr-3 font-semibold">{r.label}</td>
                        <td className="py-2.5 pr-3 font-mono text-xs text-[#5A5854]">v{r.version}</td>
                        <td className="py-2.5 pr-3 font-mono font-bold">{formatINR(r.unit_price_paise)}</td>
                        <td className="py-2.5 pr-3">
                          <StatusBadge
                            tone={r.source === "agent" ? "orange" : r.source === "rollback" || r.source === "ticket" ? "green" : "slate"}
                          >
                            {r.source}
                          </StatusBadge>
                        </td>
                        <td className="py-2.5 pr-3 text-xs font-medium text-[#5A5854]">
                          {r.approved_by || "—"}
                        </td>
                        <td className="py-2.5 text-xs text-[#5A5854]">{formatDateTime(r.effective_from)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
          </div>
        ) : state && tab === "tickets" ? (
          <div className="grid gap-5 lg:grid-cols-5">
            <form onSubmit={handleCreateTicket} className="card-soft space-y-3 rounded-3xl p-5 lg:col-span-2">
              <h2 className="font-display text-lg font-extrabold">New Ticket</h2>
              <input
                type="text"
                placeholder="Title"
                value={tktTitle}
                onChange={(e) => setTktTitle(e.target.value)}
                className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-sm"
              />
              <select
                value={tktItemId}
                onChange={(e) => setTktItemId(e.target.value)}
                className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-sm"
              >
                {state.items.map((i) => (
                  <option key={i.id} value={i.id}>{i.name} ({i.unit})</option>
                ))}
              </select>
              <input
                type="text"
                inputMode="decimal"
                placeholder="Approved price (₹)"
                value={tktPrice}
                onChange={(e) => setTktPrice(e.target.value)}
                className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 font-mono text-sm"
              />
              <textarea
                rows={3}
                placeholder="Instructions"
                value={tktBody}
                onChange={(e) => setTktBody(e.target.value)}
                className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-sm"
              />
              <BubbleButton type="submit" disabled={tktBusy} className="w-full rounded-2xl bg-[#1A1A1C] py-3 text-sm font-bold text-white">
                Create Ticket
              </BubbleButton>
            </form>
            <section className="card-soft space-y-3 rounded-3xl p-5 lg:col-span-3">
              <h2 className="font-display text-lg font-extrabold">Tickets</h2>
              {state.tickets.map((t) => (
                <div key={t.id} className="rounded-2xl border border-[#1A1A1C]/10 bg-white p-4">
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono text-xs font-extrabold text-[#046C4E]">{t.ticket_code}</span>
                    <StatusBadge tone={t.status === "applied" ? "green" : "slate"}>{t.status}</StatusBadge>
                  </div>
                  <p className="mt-1 text-sm font-bold">{t.title}</p>
                  <p className="mt-0.5 font-mono text-xs text-[#5A5854]">
                    {t.target_item_name} → {formatINR(t.approved_price_paise)}
                  </p>
                </div>
              ))}
            </section>
          </div>
        ) : (
          <section className="card-soft space-y-3 rounded-3xl p-5">
            <h2 className="font-display text-lg font-extrabold">Orders ({orders.length})</h2>
            {orders.length === 0 ? (
              <p className="text-sm text-[#5A5854]">No orders yet.</p>
            ) : (
              orders.map((o) => (
                <article key={o.id} className="rounded-2xl border border-[#1A1A1C]/10 bg-white p-4">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-sm font-extrabold">{o.order_number}</span>
                      <span className="text-xs text-[#5A5854]">{o.customer_display_name}</span>
                      <StatusBadge tone={o.status === "refunded" || o.status === "partially_refunded" ? "green" : "slate"}>
                        {o.status}
                      </StatusBadge>
                      {o.from_saved_cart && (
                        <StatusBadge tone="amber" icon={<Clock className="h-3 w-3" />}>
                          Saved cart
                        </StatusBadge>
                      )}
                    </div>
                    <span className="font-mono text-sm font-extrabold">
                      {formatINR(o.paid_paise)}
                      {o.refunded_paise > 0 && (
                        <span className="ml-2 text-xs text-[#059669]">−{formatINR(o.refunded_paise)}</span>
                      )}
                    </span>
                  </div>
                  <p className="mt-1.5 text-xs text-[#5A5854]">
                    {o.items.map((oi) => `${oi.item_name} ${formatQty(oi.quantity_milli, oi.unit)}`).join(" · ")}
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    {o.status !== "cancelled" && (
                      <button
                        type="button"
                        onClick={() => void handleCancelOrder(o.id)}
                        className="rounded-full border border-[#1A1A1C]/15 px-3 py-1 text-xs font-semibold hover:border-[#FF4F17] hover:text-[#C83509]"
                      >
                        Cancel
                      </button>
                    )}
                    {o.refundable_balance_paise > 0 && (
                      <button
                        type="button"
                        onClick={() => setRefundOrderId((c) => (c === o.id ? null : o.id))}
                        className="rounded-full bg-[#FEF4E2] px-3 py-1 text-xs font-bold text-[#9A5204]"
                      >
                        Partial refund
                      </button>
                    )}
                  </div>
                  {refundOrderId === o.id && (
                    <form
                      onSubmit={(e) => void handleRefundSubmit(e, o.id)}
                      className="mt-3 flex flex-col gap-2 rounded-2xl bg-[#ECE9E2]/60 p-3 sm:flex-row sm:items-center"
                    >
                      <input
                        type="text"
                        inputMode="decimal"
                        placeholder="₹"
                        value={refundAmt}
                        onChange={(e) => setRefundAmt(e.target.value)}
                        className="w-full rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 font-mono text-xs sm:w-24"
                      />
                      <input
                        type="text"
                        placeholder="Reason"
                        value={refundReason}
                        onChange={(e) => setRefundReason(e.target.value)}
                        className="flex-1 rounded-xl border border-[#1A1A1C]/15 bg-white px-3 py-2 text-xs"
                      />
                      <label className="flex items-center gap-1.5 text-xs font-medium">
                        <input
                          type="checkbox"
                          checked={refundApplies}
                          onChange={(e) => setRefundApplies(e.target.checked)}
                          className="accent-[#FF4F17]"
                        />
                        This error
                      </label>
                      <button type="submit" className="rounded-xl bg-[#1A1A1C] px-4 py-2 text-xs font-bold text-white">
                        Save
                      </button>
                    </form>
                  )}
                </article>
              ))
            )}
          </section>
        )}
      </main>

      {showResetConfirm && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-[#1A1A1C]/50 p-4 backdrop-blur-sm">
          <div className="card-soft w-full max-w-xs rounded-3xl p-6 text-center">
            <h3 className="font-display text-lg font-black">Reset demo?</h3>
            <p className="mt-1 text-xs text-[#5A5854]">Restores clean seed data.</p>
            <div className="mt-5 grid grid-cols-2 gap-2.5">
              <button
                type="button"
                onClick={() => setShowResetConfirm(false)}
                className="rounded-2xl border border-[#1A1A1C]/15 py-2.5 text-xs font-bold"
              >
                Cancel
              </button>
              <BubbleButton
                type="button"
                disabled={resetting}
                onClick={() => void handleResetDemo()}
                className="rounded-2xl bg-[#FF4F17] py-2.5 text-xs font-bold text-white"
              >
                {resetting ? "Resetting..." : "Reset"}
              </BubbleButton>
            </div>
          </div>
        </div>
      )}
    </AppShell>
  );
}
