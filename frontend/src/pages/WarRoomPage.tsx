import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { motion, useReducedMotion } from "framer-motion";
import {
  AlertTriangle,
  Calculator,
  CheckCircle2,
  Clock,
  Database,
  ExternalLink,
  Flame,
  Hand,
  HelpCircle,
  Loader2,
  Lock,
  Plus,
  Radar,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Sparkles,
} from "lucide-react";
import {
  api,
  ApiError,
  type IncidentListResponse,
  type IncidentSnapshot,
  type PlanLineRecord,
} from "../api/client";
import { AppShell } from "../components/AppShell";
import { BubbleButton } from "../components/BubbleButton";
import { CoinBurst } from "../components/CoinBurst";
import { EvidenceCards } from "../components/EvidenceCards";
import { HoldToApprove } from "../components/HoldToApprove";
import { OwedCounter } from "../components/OwedCounter";
import { clearStoredPin, PinGate, readStoredPin } from "../components/PinGate";
import { PipelineRail } from "../components/PipelineRail";
import { StatusBadge } from "../components/StatusBadge";
import { useToast } from "../components/Toast";
import { WarRoomCharts } from "../components/WarRoomCharts";
import { WhyDrawer } from "../components/WhyDrawer";
import { usePolling } from "../hooks/usePolling";
import { formatINR, formatQty } from "../utils/format";

type RippleFilter = "all" | "affected" | "excluded" | "review";
type IntakeMode = "ai" | "manual";

function plainAuditNote(text: string): string {
  return text
    .replaceAll("action_matches_approved_ticket is false", "the change did not match the ticket")
    .replaceAll("action_matches_approved_ticket is true", "the change matched the ticket")
    .replaceAll("action_matches_approved_ticket", "ticket match")
    .replaceAll("product_differs_from_ticket", "product mismatch")
    .replaceAll("price_differs_from_ticket", "price mismatch")
    .replaceAll("claimed_approved_untrusted", "approval claim")
    .replaceAll("untrusted_approval_claim", "approval claim")
    .replaceAll("claimed_approved", "approval claim")
    .replaceAll("code_verdict is PASS", "math checks passed")
    .replaceAll("code_verdict is REJECT", "math checks failed")
    .replaceAll("code_verdict is REVIEW", "math checks asked for review")
    .replaceAll("code_verdict", "math check");
}

export default function WarRoomPage() {
  const [pin, setPin] = useState<string>(() => readStoredPin());
  if (!pin) {
    return <PinGate title="War Room" onUnlocked={(p) => setPin(p)} />;
  }
  return (
    <WarRoomConsole
      pin={pin}
      onLock={() => {
        clearStoredPin();
        setPin("");
      }}
    />
  );
}

function WarRoomConsole({ pin, onLock }: { pin: string; onLock: () => void }) {
  const { pushToast } = useToast();
  const [searchParams] = useSearchParams();
  const requestedIdParam = searchParams.get("id");
  const requestedId = requestedIdParam ? Number(requestedIdParam) : null;
  const reduced = useReducedMotion();
  const [listing, setListing] = useState<IncidentListResponse | null>(null);
  const [activeId, setActiveId] = useState<number | null>(
    requestedId && Number.isFinite(requestedId) ? requestedId : null
  );
  const [snapshot, setSnapshot] = useState<IncidentSnapshot | null>(null);
  const [showNewForm, setShowNewForm] = useState(false);

  const [intakeMode, setIntakeMode] = useState<IntakeMode>("ai");
  const [complaint, setComplaint] = useState("");
  const [selectedActionId, setSelectedActionId] = useState("");

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<
    "create" | "investigate" | "trace" | "plan" | "audit" | "approve" | "execute" | "select" | null
  >(null);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<RippleFilter>("all");
  const [drawerLine, setDrawerLine] = useState<PlanLineRecord | null>(null);
  const [rippleKey, setRippleKey] = useState(0);
  const [coinBurstKey, setCoinBurstKey] = useState(0);

  const loadList = useCallback(async () => {
    try {
      const data = await api.listIncidents(pin);
      setListing(data);
      setActiveId((cur) => {
        if (
          requestedId &&
          Number.isFinite(requestedId) &&
          data.incidents.some((i) => i.id === requestedId) &&
          cur === requestedId
        ) {
          return cur;
        }
        if (cur !== null && data.incidents.some((i) => i.id === cur)) return cur;
        if (
          requestedId &&
          Number.isFinite(requestedId) &&
          data.incidents.some((i) => i.id === requestedId)
        ) {
          return requestedId;
        }
        return data.incidents[0]?.id ?? null;
      });
      const firstOpen = data.agent_actions.find((a) => !a.existing_incident_id);
      if (firstOpen) setSelectedActionId((cur) => cur || String(firstOpen.id));
      setError(null);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        onLock();
        return;
      }
      setError(err instanceof ApiError ? err.message : "Could not load.");
    } finally {
      setLoading(false);
    }
  }, [pin, onLock, requestedId]);

  const loadSnapshot = useCallback(
    async (id: number) => {
      try {
        const snap = await api.getIncident(pin, id);
        setSnapshot(snap);
      } catch (err) {
        if (err instanceof ApiError && err.status === 401) {
          onLock();
          return;
        }
        setError(err instanceof ApiError ? err.message : "Could not load.");
      }
    },
    [pin, onLock]
  );

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (activeId !== null) void loadSnapshot(activeId);
    else setSnapshot(null);
  }, [activeId, loadSnapshot]);

  usePolling(
    () => {
      if (activeId !== null && busy === null) return loadSnapshot(activeId);
    },
    4000,
    activeId !== null
  );

  async function handleOpenIncident(e: FormEvent) {
    e.preventDefault();
    const cleaned = complaint.trim();
    if (!cleaned) {
      setError("Enter a complaint.");
      return;
    }
    setBusy("create");
    setError(null);
    try {
      const created =
        intakeMode === "ai"
          ? await api.investigateNewIncident(pin, cleaned)
          : await api.createIncident(pin, {
              complaint_text: cleaned,
              agent_action_id: Number(selectedActionId),
            });
      setSnapshot(created);
      setActiveId(created.id);
      setShowNewForm(false);
      pushToast(
        created.agent_action_id ? "green" : "amber",
        created.agent_action_id ? "Action matched" : "Sent to review"
      );
      await loadList();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleRetryAI() {
    if (!snapshot) return;
    setBusy("investigate");
    setError(null);
    try {
      const updated = await api.reinvestigateIncident(pin, snapshot.id);
      setSnapshot(updated);
      await loadList();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleAttachManualAction(actionId: number) {
    if (!snapshot) return;
    setBusy("select");
    setError(null);
    try {
      const updated = await api.selectIncidentAction(pin, snapshot.id, actionId);
      setSnapshot(updated);
      pushToast("amber", "Manual action attached");
      await loadList();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleTrace() {
    if (!snapshot) return;
    setBusy("trace");
    setError(null);
    try {
      const updated = await api.traceIncident(pin, snapshot.id);
      setSnapshot(updated);
      setRippleKey((k) => k + 1);
      setFilter("all");
      pushToast("ink", "Orders traced");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Trace failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handlePlan() {
    if (!snapshot) return;
    setBusy("plan");
    setError(null);
    try {
      const updated = await api.planIncident(pin, snapshot.id);
      setSnapshot(updated);
      setRippleKey((k) => k + 1);
      pushToast("orange", `Calculated ${formatINR(updated.still_owed_paise)}`);
      await loadList();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleAudit() {
    if (!snapshot) return;
    setBusy("audit");
    setError(null);
    try {
      const updated = await api.auditIncident(pin, snapshot.id);
      setSnapshot(updated);
      const v = updated.current_plan?.audit_verdict;
      pushToast(v === "PASS" ? "green" : v === "REJECT" ? "orange" : "amber", `Audit: ${v}`);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Audit failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleApprove() {
    if (!snapshot || !snapshot.current_plan?.plan_hash) return;
    setBusy("approve");
    setError(null);
    try {
      const updated = await api.approveIncident(pin, snapshot.id, {
        plan_id: snapshot.current_plan.id,
        plan_hash: snapshot.current_plan.plan_hash,
        approver_label: "Manager",
      });
      setSnapshot(updated);
      pushToast("green", "Approval signed");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Approval failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleExecute() {
    if (!snapshot) return;
    setBusy("execute");
    setError(null);
    try {
      const updated = await api.executeIncident(pin, snapshot.id);
      setSnapshot(updated);
      const ex = updated.execution;
      if (ex?.already_executed) {
        pushToast("amber", "Already paid once");
      } else if (ex) {
        setCoinBurstKey((k) => k + 1);
        pushToast("green", `Returned ${formatINR(ex.total_paid_now_paise)}`);
      }
      await loadList();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "Execution failed.");
    } finally {
      setBusy(null);
    }
  }

  const plan = snapshot?.current_plan ?? null;
  const filteredLines = useMemo(() => {
    const all = plan?.lines ?? [];
    if (filter === "all") return all;
    return all.filter((l) => l.disposition === filter);
  }, [plan, filter]);

  const hasPlan = plan !== null && plan.status === "planned";
  const needsActionPick = snapshot !== null && snapshot.agent_action_id === null;
  const canAudit = hasPlan && !needsActionPick && plan.approval_status !== "executed";
  const canApprove =
    hasPlan &&
    plan.audit_verdict === "PASS" &&
    plan.approval_status !== "active" &&
    plan.approval_status !== "executed";
  const canExecute = hasPlan && plan.approval_status === "active";
  const isCompleted = snapshot?.status === "completed";

  return (
    <AppShell trailTone={isCompleted ? "emerald" : "orange"}>
      <CoinBurst triggerKey={coinBurstKey} />

      <main className="mx-auto max-w-6xl space-y-6 px-4 pt-6 sm:px-6 sm:pt-8">
        <header className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-[#FF4F17]">
              ReconPay
            </p>
            <h1 className="font-display text-3xl font-black tracking-tight text-[#1A1A1C] sm:text-4xl">
              War Room
            </h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {listing && listing.incidents.length > 0 && (
              <select
                aria-label="Incident"
                value={activeId ?? ""}
                onChange={(e) => setActiveId(Number(e.target.value))}
                className="rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] px-3 py-1.5 font-mono text-xs font-bold"
              >
                {listing.incidents.map((inc) => (
                  <option key={inc.id} value={inc.id}>
                    {inc.incident_code}
                    {inc.selection_mode === "auto_mixup" ? " [Detected]" : ""} ·{" "}
                    {formatINR(inc.still_owed_paise)}
                  </option>
                ))}
              </select>
            )}
            <BubbleButton
              type="button"
              onClick={() => setShowNewForm((s) => !s)}
              className="rounded-full bg-[#1A1A1C] px-3.5 py-1.5 text-xs font-bold text-white hover:bg-[#FF4F17]"
            >
              <Plus className="h-3.5 w-3.5" />
              New
            </BubbleButton>
            <button
              type="button"
              aria-label="Refresh"
              onClick={() => {
                void loadList();
                if (activeId !== null) void loadSnapshot(activeId);
              }}
              className="flex h-8 w-8 items-center justify-center rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8]"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
            <button
              type="button"
              onClick={onLock}
              className="inline-flex items-center gap-1 rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] px-3 py-1.5 text-xs font-bold"
            >
              <Lock className="h-3 w-3" />
              Lock
            </button>
          </div>
        </header>

        {error && (
          <div role="alert" className="flex items-center gap-2 rounded-2xl bg-[#FFF0EB] px-4 py-3 text-xs font-bold text-[#C83509]">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {loading && (
          <div className="space-y-4">
            <div className="h-24 animate-pulse rounded-3xl bg-[#ECE9E2]" />
            <div className="h-48 animate-pulse rounded-3xl bg-[#ECE9E2]" />
          </div>
        )}

        {/* Intake card */}
        {!loading && (!snapshot || showNewForm) && (
          <section className="card-soft rounded-[2rem] p-6 sm:p-7">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h2 className="font-display text-xl font-black text-[#1A1A1C]">
                New complaint
              </h2>
              <div className="flex rounded-full border border-[#1A1A1C]/12 bg-[#ECE9E2] p-1">
                <button
                  type="button"
                  onClick={() => setIntakeMode("ai")}
                  className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-bold transition ${
                    intakeMode === "ai" ? "bg-[#1A1A1C] text-white" : "text-[#5A5854]"
                  }`}
                >
                  <Sparkles className="h-3 w-3" />
                  AI
                </button>
                <button
                  type="button"
                  onClick={() => setIntakeMode("manual")}
                  className={`inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-bold transition ${
                    intakeMode === "manual" ? "bg-[#D97706] text-white" : "text-[#5A5854]"
                  }`}
                >
                  <Hand className="h-3 w-3" />
                  Manual
                </button>
              </div>
            </div>

            <form onSubmit={handleOpenIncident} className="mt-5 space-y-4">
              <textarea
                rows={2}
                value={complaint}
                onChange={(e) => setComplaint(e.target.value)}
                placeholder="Type complaint (English, Hindi, Telugu mix welcome)"
                className="w-full rounded-2xl border border-[#1A1A1C]/15 bg-white px-4 py-3 text-sm text-[#1A1A1C] placeholder-[#8E8A82]"
              />

              {intakeMode === "manual" && (
                <div className="grid gap-2.5 sm:grid-cols-2">
                  {listing?.agent_actions.map((a) => {
                    const taken = a.existing_incident_id !== null;
                    const selected = String(a.id) === selectedActionId;
                    return (
                      <button
                        key={a.id}
                        type="button"
                        disabled={taken}
                        onClick={() => setSelectedActionId(String(a.id))}
                        className={`rounded-2xl border p-3.5 text-left transition ${
                          taken
                            ? "opacity-45 border-[#1A1A1C]/10 bg-[#ECE9E2]"
                            : selected
                            ? "border-[#FF4F17] bg-[#FFF0EB]"
                            : "border-[#1A1A1C]/12 bg-white hover:border-[#1A1A1C]/35"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono text-xs font-extrabold">
                            {a.action_code} · {a.item_name}
                          </span>
                          <StatusBadge tone={taken ? "slate" : a.is_rolled_back ? "green" : "orange"}>
                            {taken ? "Taken" : a.is_rolled_back ? "Rolled back" : "Active"}
                          </StatusBadge>
                        </div>
                        <p className="mt-1 font-mono text-xs text-[#5A5854]">
                          {formatINR(a.before_price_paise)} → {formatINR(a.after_price_paise)}
                        </p>
                      </button>
                    );
                  })}
                </div>
              )}

              <div className="flex flex-wrap gap-2.5">
                <BubbleButton
                  type="submit"
                  disabled={busy === "create" || (intakeMode === "manual" && !selectedActionId)}
                  className="rounded-full bg-[#FF4F17] px-6 py-3 text-sm font-bold text-white hover:bg-[#E6420F] disabled:opacity-45"
                >
                  {busy === "create" ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : intakeMode === "ai" ? (
                    <Sparkles className="h-4 w-4" />
                  ) : (
                    <Hand className="h-4 w-4" />
                  )}
                  {intakeMode === "ai" ? "Investigate" : "Open Manual"}
                </BubbleButton>
                {snapshot && (
                  <button
                    type="button"
                    onClick={() => setShowNewForm(false)}
                    className="rounded-full border border-[#1A1A1C]/15 px-5 py-3 text-xs font-bold"
                  >
                    Cancel
                  </button>
                )}
              </div>
            </form>
          </section>
        )}

        {!loading && snapshot && (
          <>
            {/* Complaint title + step buttons */}
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-extrabold text-[#1A1A1C]">
                    {snapshot.incident_code}
                  </span>
                  {snapshot.selection_mode === "auto_mixup" ? (
                    <StatusBadge tone="orange" icon={<Radar className="h-3 w-3" />}>
                      {snapshot.detection_label || "Detected by ReconPay"}
                    </StatusBadge>
                  ) : snapshot.selection_mode === "ai_investigator" ? (
                    <StatusBadge tone={needsActionPick ? "amber" : "green"} icon={<Sparkles className="h-3 w-3" />}>
                      {needsActionPick ? "Review" : "AI verified"}
                    </StatusBadge>
                  ) : (
                    <StatusBadge tone="amber" icon={<Hand className="h-3 w-3" />}>
                      Manual
                    </StatusBadge>
                  )}
                  {(snapshot.ai_cached || plan?.audit_llm_cached) && (
                    <StatusBadge tone="amber" icon={<Database className="h-3 w-3" />}>
                      Cached
                    </StatusBadge>
                  )}
                </div>
                <p className="mt-1.5 max-w-2xl text-base font-semibold text-[#1A1A1C] sm:text-lg">
                  {snapshot.selection_mode === "auto_mixup"
                    ? snapshot.investigation?.alert_message || snapshot.complaint_text
                    : `“${snapshot.complaint_text}”`}
                </p>
                {snapshot.selection_mode === "auto_mixup" && snapshot.investigation?.reasoning && (
                  <p className="mt-1 max-w-2xl text-xs font-medium text-[#5A5854]">
                    {snapshot.investigation.reasoning}
                  </p>
                )}
              </div>
              {!isCompleted && (
                <div className="flex flex-wrap gap-2">
                  <BubbleButton
                    type="button"
                    disabled={busy !== null || needsActionPick}
                    onClick={() => void handleTrace()}
                    className="rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] px-4 py-2 text-xs font-bold text-[#1A1A1C] disabled:opacity-40"
                  >
                    {busy === "trace" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Search className="h-3.5 w-3.5" />}
                    Trace
                  </BubbleButton>
                  <BubbleButton
                    type="button"
                    disabled={busy !== null || needsActionPick}
                    onClick={() => void handlePlan()}
                    className="rounded-full bg-[#FF4F17] px-4 py-2 text-xs font-bold text-white disabled:opacity-40"
                  >
                    {busy === "plan" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Calculator className="h-3.5 w-3.5" />}
                    Calculate
                  </BubbleButton>
                  <BubbleButton
                    type="button"
                    disabled={busy !== null || !canAudit}
                    onClick={() => void handleAudit()}
                    className="rounded-full bg-[#1A1A1C] px-4 py-2 text-xs font-bold text-white disabled:opacity-40"
                  >
                    {busy === "audit" ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <ShieldCheck className="h-3.5 w-3.5" />}
                    Audit
                  </BubbleButton>
                </div>
              )}
            </div>

            {/* 8 steps on the glowing Money Trail */}
            <div className="card-soft rounded-3xl px-4 py-5 sm:px-6">
              <PipelineRail steps={snapshot.pipeline} completed={isCompleted} />
            </div>

            {/* REVIEW panel */}
            {needsActionPick && (
              <section className="rounded-3xl border-2 border-[#D97706]/60 bg-[#FEF4E2] p-5 sm:p-6">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="font-display text-lg font-black text-[#9A5204]">
                      Needs review
                    </h2>
                    <p className="mt-1 text-xs font-medium text-[#1A1A1C]">
                      {snapshot.review_reason || "No confident match."}
                    </p>
                  </div>
                  <BubbleButton
                    type="button"
                    disabled={busy !== null}
                    onClick={() => void handleRetryAI()}
                    className="rounded-full bg-[#1A1A1C] px-4 py-2 text-xs font-bold text-white"
                  >
                    <Sparkles className="h-3.5 w-3.5" />
                    Retry AI
                  </BubbleButton>
                </div>
                <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
                  {listing?.agent_actions.map((a) => {
                    const taken = a.existing_incident_id !== null;
                    return (
                      <button
                        key={a.id}
                        type="button"
                        disabled={taken || busy !== null}
                        onClick={() => void handleAttachManualAction(a.id)}
                        className="rounded-2xl border border-[#1A1A1C]/12 bg-white p-3.5 text-left disabled:opacity-45"
                      >
                        <span className="font-mono text-xs font-extrabold">
                          {a.action_code} · {a.item_name}
                        </span>
                        <p className="mt-0.5 font-mono text-xs text-[#5A5854]">
                          {formatINR(a.before_price_paise)} → {formatINR(a.after_price_paise)}
                        </p>
                      </button>
                    );
                  })}
                </div>
              </section>
            )}

            {/* Giant hero counter */}
            <OwedCounter
              stillOwedPaise={snapshot.still_owed_paise}
              affectedCount={plan?.affected_count ?? 0}
              reviewCount={needsActionPick ? 1 : plan?.review_count ?? 0}
              hasPlan={hasPlan}
              completed={isCompleted}
              paidPaise={plan?.total_paid_paise ?? 0}
              correctPaise={plan?.total_correct_paise ?? 0}
              previousRefundedPaise={plan?.total_previous_refunded_paise ?? 0}
              owedPlanPaise={plan?.total_refund_paise ?? 0}
            />

            {/* Real-data Recharts visualizations */}
            {hasPlan && plan && <WarRoomCharts plan={plan} completed={isCompleted} />}

            {/* Audit + Approve / Execute */}
            {hasPlan && plan && (
              <section className="grid gap-4 lg:grid-cols-2">
                <div className="card-soft rounded-3xl p-5 sm:p-6">
                  <div className="flex items-center justify-between gap-2">
                    <h2 className="font-display text-base font-extrabold">Audit</h2>
                    {plan.audit_verdict ? (
                      <StatusBadge
                        tone={plan.audit_verdict === "PASS" ? "green" : plan.audit_verdict === "REJECT" ? "orange" : "amber"}
                      >
                        {plan.audit_verdict}
                      </StatusBadge>
                    ) : (
                      <StatusBadge tone="slate">Pending</StatusBadge>
                    )}
                  </div>

                  {!plan.audit_verdict ? (
                    <BubbleButton
                      type="button"
                      disabled={busy !== null}
                      onClick={() => void handleAudit()}
                      className="mt-4 rounded-2xl bg-[#1A1A1C] px-5 py-3 text-sm font-bold text-white"
                    >
                      {busy === "audit" ? <Loader2 className="h-4 w-4 animate-spin" /> : <ShieldCheck className="h-4 w-4" />}
                      Run Audit
                    </BubbleButton>
                  ) : (
                    <div className="mt-4 space-y-3">
                      <div className="grid grid-cols-2 gap-3 rounded-2xl bg-[#ECE9E2]/70 p-3.5 text-xs">
                        <div>
                          <p className="font-bold uppercase tracking-wider text-[#5A5854]">Code Math</p>
                          <p className={`mt-0.5 font-mono text-sm font-extrabold ${plan.audit_code_verdict === "PASS" ? "text-[#046C4E]" : "text-[#C83509]"}`}>
                            {plan.audit_code_verdict} · {formatINR(plan.audit_recomputed_total_paise)}
                          </p>
                        </div>
                        <div>
                          <p className="font-bold uppercase tracking-wider text-[#5A5854]">AI Check</p>
                          <p className="mt-0.5 font-mono text-sm font-extrabold text-[#1A1A1C]">
                            {plan.audit_llm_verdict}
                          </p>
                        </div>
                      </div>
                      {plan.audit_discrepancies && plan.audit_discrepancies.length > 0 && (
                        <ul className="space-y-1 rounded-2xl bg-[#FFF0EB] p-3 text-xs font-semibold text-[#C83509]">
                          {plan.audit_discrepancies.map((d, i) => (
                            <li key={i}>• {d.detail}</li>
                          ))}
                        </ul>
                      )}
                      {plan.audit_llm_challenges && plan.audit_llm_challenges.length > 0 && (
                        <ul className="space-y-1 rounded-2xl bg-white p-3 text-xs text-[#5A5854]">
                          {plan.audit_llm_challenges.map((c, i) => (
                            <li key={i}>• {plainAuditNote(c)}</li>
                          ))}
                        </ul>
                      )}
                    </div>
                  )}
                </div>

                <div className="card-soft rounded-3xl p-5 sm:p-6">
                  <h2 className="mb-4 font-display text-base font-extrabold">
                    Approve & Return
                  </h2>
                  {isCompleted ? (
                    <div className="space-y-3 rounded-2xl bg-[#E7F7F0] p-4">
                      <p className="flex items-center gap-2 text-sm font-extrabold text-[#046C4E]">
                        <CheckCircle2 className="h-5 w-5" />
                        {formatINR(snapshot.total_refunded_paise)} returned
                      </p>
                      <div className="flex flex-wrap gap-2">
                        {plan.lines
                          .filter((l) => l.disposition === "affected" && l.customer_me_path)
                          .map((l) => (
                            <Link
                              key={l.id}
                              to={l.customer_me_path!}
                              className="inline-flex items-center gap-1 rounded-full bg-white px-3 py-1 text-xs font-bold text-[#046C4E] shadow-sm"
                            >
                              {l.customer_display_name} · {formatINR(l.calculated_refund_paise)}
                              <ExternalLink className="h-3 w-3" />
                            </Link>
                          ))}
                      </div>
                    </div>
                  ) : canExecute ? (
                    <div className="space-y-3">
                      <div className="rounded-2xl bg-[#E7F7F0] p-3 text-xs font-bold text-[#046C4E]">
                        Approved · #{plan.approved_plan_hash?.slice(0, 8)}
                      </div>
                      <BubbleButton
                        type="button"
                        disabled={busy !== null}
                        onClick={() => void handleExecute()}
                        className="w-full rounded-2xl bg-[#059669] px-6 py-4 text-base font-black text-white shadow-lg shadow-[#059669]/30 hover:bg-[#047857]"
                      >
                        {busy === "execute" ? <Loader2 className="h-5 w-5 animate-spin" /> : <Send className="h-5 w-5" />}
                        Execute {formatINR(plan.total_refund_paise)}
                      </BubbleButton>
                    </div>
                  ) : (
                    <HoldToApprove
                      amountPaise={plan.total_refund_paise}
                      planHash={plan.plan_hash || ""}
                      disabled={!canApprove}
                      busy={busy === "approve"}
                      onConfirm={() => void handleApprove()}
                    />
                  )}
                </div>
              </section>
            )}

            {snapshot.evidence && (
              <EvidenceCards evidence={snapshot.evidence} aiCached={snapshot.ai_cached} />
            )}

            {/* Order Ripple */}
            {!needsActionPick && (
              <section className="space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="font-display text-lg font-extrabold text-[#1A1A1C]">
                    Order Ripple
                  </h2>
                  {plan && (
                    <div className="flex flex-wrap gap-1.5">
                      {(
                        [
                          { id: "all", label: `All ${plan.lines.length}` },
                          { id: "affected", label: `${isCompleted ? "Returned" : "Owed"} ${plan.affected_count}` },
                          { id: "excluded", label: `Excluded ${plan.excluded_count}` },
                          ...(plan.review_count > 0 ? [{ id: "review" as const, label: `Review ${plan.review_count}` }] : []),
                        ] as const
                      ).map((f) => (
                        <button
                          key={f.id}
                          type="button"
                          onClick={() => setFilter(f.id)}
                          className={`rounded-full px-3 py-1 text-xs font-bold transition ${
                            filter === f.id
                              ? "bg-[#1A1A1C] text-white"
                              : "border border-[#1A1A1C]/12 bg-[#FBFAF8] text-[#5A5854]"
                          }`}
                        >
                          {f.label}
                        </button>
                      ))}
                    </div>
                  )}
                </div>

                {!plan ? (
                  <div className="card-soft rounded-3xl p-10 text-center text-sm font-semibold text-[#5A5854]">
                    Run Trace to inspect orders.
                  </div>
                ) : (
                  <div key={rippleKey} className="space-y-2.5">
                    {filteredLines.map((line, idx) => {
                      const isAffected = line.disposition === "affected";
                      const isReview = line.disposition === "review";
                      const returnedRow = isAffected && isCompleted;
                      return (
                        <motion.button
                          key={line.id}
                          type="button"
                          onClick={() => setDrawerLine(line)}
                          initial={reduced ? false : { opacity: 0, y: 12 }}
                          animate={{ opacity: isAffected || isReview ? 1 : 0.6, y: 0 }}
                          transition={reduced ? { duration: 0 } : { delay: Math.min(idx * 0.05, 0.35) }}
                          className={`flex w-full flex-col justify-between gap-3 rounded-3xl px-5 py-4 text-left transition hover:opacity-100 sm:flex-row sm:items-center ${
                            returnedRow
                              ? "border-2 border-[#059669]/50 bg-[#E7F7F0]/75"
                              : isAffected
                              ? "border-2 border-[#FF4F17] bg-[#FFF0EB]/85 shadow-[0_12px_26px_-16px_rgba(255,79,23,0.45)]"
                              : isReview
                              ? "border-2 border-[#D97706]/50 bg-[#FEF4E2]"
                              : "card-soft"
                          }`}
                        >
                          <div className="min-w-0 flex-1">
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="font-mono text-sm font-extrabold text-[#1A1A1C]">
                                {line.order_number}
                              </span>
                              <span className="text-xs font-semibold text-[#5A5854]">
                                {line.customer_display_name}
                              </span>
                              {returnedRow && (
                                <StatusBadge tone="green" icon={<CheckCircle2 className="h-3 w-3" />}>
                                  Returned
                                </StatusBadge>
                              )}
                              {isAffected && !isCompleted && (
                                <StatusBadge tone="orange" icon={<Flame className="h-3 w-3" />}>
                                  {line.reason_code === "old_cart_after_rollback" ? "Old cart" : "Owed"}
                                </StatusBadge>
                              )}
                              {isReview && <StatusBadge tone="amber">Review</StatusBadge>}
                              {!isAffected && !isReview && (
                                <StatusBadge tone="slate">
                                  {line.reason_code.replaceAll("_", " ")}
                                </StatusBadge>
                              )}
                              {line.from_saved_cart && !isAffected && (
                                <StatusBadge tone="amber" icon={<Clock className="h-3 w-3" />}>
                                  Saved
                                </StatusBadge>
                              )}
                            </div>
                            <p className="mt-1 text-xs text-[#5A5854]">
                              {line.items_summary
                                .map((it) => `${formatQty(it.quantity_milli, it.unit)} ${it.name}`)
                                .join(" · ")}
                              {" — "}
                              {line.reason_text}
                            </p>
                          </div>

                          <div className="flex items-center justify-between gap-4 sm:justify-end">
                            <div className="sm:text-right">
                              <p
                                className={`font-mono text-2xl font-extrabold tabular-nums ${
                                  returnedRow
                                    ? "text-[#059669]"
                                    : isAffected && hasPlan
                                    ? "text-[#FF4F17]"
                                    : "text-[#5A5854]"
                                }`}
                              >
                                {hasPlan ? formatINR(line.calculated_refund_paise) : isAffected ? "Flagged" : "₹0"}
                              </p>
                              <p className="text-[10px] font-semibold text-[#5A5854]">
                                Paid {formatINR(line.paid_paise)}
                              </p>
                            </div>
                            <span className="inline-flex items-center gap-1 rounded-full border border-[#1A1A1C]/15 bg-white px-3 py-1 text-xs font-bold text-[#1A1A1C]">
                              <HelpCircle className="h-3.5 w-3.5" />
                              Why
                            </span>
                          </div>
                        </motion.button>
                      );
                    })}
                  </div>
                )}
              </section>
            )}
          </>
        )}
      </main>

      <WhyDrawer line={drawerLine} onClose={() => setDrawerLine(null)} />
    </AppShell>
  );
}
