import {
  AlertTriangle,
  ArrowRight,
  Bot,
  CheckCircle2,
  Database,
  FileText,
  Hand,
  Radar,
  Sparkles,
} from "lucide-react";
import type { IncidentEvidence } from "../api/client";
import { formatDateTime, formatINR } from "../utils/format";
import { StatusBadge } from "./StatusBadge";

export function EvidenceCards({
  evidence,
  aiCached = false,
}: {
  evidence: IncidentEvidence;
  aiCached?: boolean;
}) {
  const { ticket, agent_action: action, checks, mixup } = evidence;
  const isMixup = evidence.mode === "auto_mixup" && mixup?.verified;

  return (
    <section className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-lg font-extrabold tracking-tight text-[#1A1A1C]">
          {isMixup ? "Price Mix-up Evidence" : "Ticket vs Action"}
        </h2>
        <div className="flex flex-wrap items-center gap-2">
          {isMixup ? (
            <StatusBadge tone="orange" icon={<Radar className="h-3 w-3" />}>
              {evidence.badge_label || "Detected by ReconPay"}
            </StatusBadge>
          ) : evidence.mode === "ai_investigator" ? (
            <StatusBadge tone="green" icon={<Sparkles className="h-3 w-3" />}>
              AI verified
            </StatusBadge>
          ) : (
            <StatusBadge tone="amber" icon={<Hand className="h-3 w-3" />}>
              Manual
            </StatusBadge>
          )}
          {aiCached && (
            <StatusBadge tone="amber" icon={<Database className="h-3 w-3" />}>
              Cached
            </StatusBadge>
          )}
          {checks.proof_valid ? (
            <StatusBadge tone="green" icon={<CheckCircle2 className="h-3 w-3" />}>
              Matches ticket
            </StatusBadge>
          ) : (
            <StatusBadge tone="orange" icon={<AlertTriangle className="h-3 w-3" />}>
              {isMixup ? "Unapproved mix-up" : "Mismatch"}
            </StatusBadge>
          )}
        </div>
      </div>

      {isMixup && mixup ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <article className="card-soft rounded-3xl p-5">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.16em] text-[#9A5204]">
                <Radar className="h-4 w-4" />
                Source Product (Copied)
              </span>
              <span className="font-mono text-xs font-bold text-[#9A5204]">NO TICKET</span>
            </div>
            <h3 className="mt-3 text-base font-bold text-[#1A1A1C]">
              {mixup.alert_message}
            </h3>
            <div className="mt-4 grid grid-cols-2 gap-3 rounded-2xl bg-[#FEF4E2] p-3.5">
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wider text-[#9A5204]/80">
                  Copied From
                </p>
                <p className="mt-0.5 text-base font-extrabold text-[#1A1A1C]">
                  {mixup.source_item_name}
                </p>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wider text-[#9A5204]/80">
                  Source Price
                </p>
                <p className="mt-0.5 font-mono text-base font-extrabold text-[#9A5204]">
                  {formatINR(mixup.source_price_paise)}
                </p>
              </div>
            </div>
          </article>

          <article className="rounded-3xl border-2 border-[#FF4F17] bg-[#FBFAF8] p-5 shadow-[0_14px_34px_-20px_rgba(255,79,23,0.45)]">
            <div className="flex items-center justify-between gap-2">
              <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.16em] text-[#C83509]">
                <Bot className="h-4 w-4" />
                Affected Product
              </span>
              <span className="font-mono text-xs font-bold text-[#1A1A1C]">
                {action.action_code}
              </span>
            </div>
            <h3 className="mt-3 text-base font-bold text-[#1A1A1C]">
              {action.is_rolled_back ? "Rolled back" : "Active mix-up"}
            </h3>
            <div className="mt-4 grid grid-cols-2 gap-3 rounded-2xl bg-[#FFF0EB] p-3.5">
              <div>
                <p className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[#5A5854]">
                  Affected
                  <span className="rounded bg-[#FF4F17] px-1.5 py-0.5 text-[9px] font-extrabold text-white">
                    WRONG
                  </span>
                </p>
                <p className="mt-0.5 text-base font-extrabold text-[#C83509]">
                  {mixup.affected_item_name}
                </p>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wider text-[#5A5854]">
                  Price
                </p>
                <p className="mt-0.5 flex items-center gap-1 font-mono text-base font-extrabold">
                  <span className="text-[#5A5854]">{formatINR(mixup.approved_price_paise)}</span>
                  <ArrowRight className="h-3.5 w-3.5 text-[#FF4F17]" />
                  <span className="text-[#FF4F17]">{formatINR(mixup.wrong_price_paise)}</span>
                </p>
              </div>
            </div>
            <p className="mt-3 text-[11px] font-medium text-[#5A5854]">
              {formatDateTime(action.window_start)} →{" "}
              {action.window_end ? formatDateTime(action.window_end) : "Active"}
            </p>
          </article>
        </div>
      ) : (
        <div className="grid gap-4 lg:grid-cols-2">
        {/* Ticket */}
        <article className="card-soft rounded-3xl p-5">
          <div className="flex items-center justify-between gap-2">
            <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.16em] text-[#046C4E]">
              <FileText className="h-4 w-4" />
              Approved Ticket
            </span>
            <span className="font-mono text-xs font-bold text-[#046C4E]">
              {ticket.ticket_code || "NONE"}
            </span>
          </div>
          <h3 className="mt-3 text-base font-bold text-[#1A1A1C]">{ticket.title}</h3>
          <div className="mt-4 grid grid-cols-2 gap-3 rounded-2xl bg-[#E7F7F0] p-3.5">
            <div>
              <p className="text-[10px] font-bold uppercase tracking-wider text-[#046C4E]/80">
                Product
              </p>
              <p className="mt-0.5 text-base font-extrabold text-[#1A1A1C]">
                {ticket.target_item_name || "None"}
              </p>
            </div>
            <div>
              <p className="text-[10px] font-bold uppercase tracking-wider text-[#046C4E]/80">
                Approved Price
              </p>
              <p className="mt-0.5 font-mono text-base font-extrabold text-[#046C4E]">
                {formatINR(ticket.approved_price_paise)}
              </p>
            </div>
          </div>
        </article>

        {/* Agent Action */}
        <article
          className={`rounded-3xl p-5 ${
            checks.proof_valid
              ? "card-soft"
              : "border-2 border-[#FF4F17] bg-[#FBFAF8] shadow-[0_14px_34px_-20px_rgba(255,79,23,0.45)]"
          }`}
        >
          <div className="flex items-center justify-between gap-2">
            <span
              className={`inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.16em] ${
                checks.proof_valid ? "text-[#5A5854]" : "text-[#C83509]"
              }`}
            >
              <Bot className="h-4 w-4" />
              Agent Log
            </span>
            <span className="font-mono text-xs font-bold text-[#1A1A1C]">
              {action.action_code}
            </span>
          </div>
          <h3 className="mt-3 text-base font-bold text-[#1A1A1C]">
            {action.is_rolled_back ? "Rolled back" : "Active change"}
          </h3>

          <div
            className={`mt-4 grid grid-cols-2 gap-3 rounded-2xl p-3.5 ${
              checks.product_mismatch ? "bg-[#FFF0EB]" : "bg-[#ECE9E2]"
            }`}
          >
            <div>
              <p className="flex items-center gap-1.5 text-[10px] font-bold uppercase tracking-wider text-[#5A5854]">
                Changed
                {checks.product_mismatch && (
                  <span className="rounded bg-[#FF4F17] px-1.5 py-0.5 text-[9px] font-extrabold text-white">
                    WRONG
                  </span>
                )}
              </p>
              <p
                className={`mt-0.5 text-base font-extrabold ${
                  checks.product_mismatch ? "text-[#C83509]" : "text-[#1A1A1C]"
                }`}
              >
                {action.target_item_name}
              </p>
            </div>
            <div>
              <p className="text-[10px] font-bold uppercase tracking-wider text-[#5A5854]">
                Price
              </p>
              <p className="mt-0.5 flex items-center gap-1 font-mono text-base font-extrabold">
                <span className="text-[#5A5854]">{formatINR(action.before_price_paise)}</span>
                <ArrowRight className="h-3.5 w-3.5 text-[#FF4F17]" />
                <span className={checks.proof_valid ? "text-[#059669]" : "text-[#FF4F17]"}>
                  {formatINR(action.after_price_paise)}
                </span>
              </p>
            </div>
          </div>
          <p className="mt-3 text-[11px] font-medium text-[#5A5854]">
            {formatDateTime(action.window_start)} →{" "}
            {action.window_end ? formatDateTime(action.window_end) : "Active"}
          </p>
        </article>
        </div>
      )}

      {checks.untrusted_approval_claim && (
        <div
          role="alert"
          className="flex items-center gap-2 rounded-2xl border border-[#D97706]/35 bg-[#FEF4E2] px-4 py-2.5 text-xs font-semibold text-[#9A5204]"
        >
          <AlertTriangle className="h-4 w-4 shrink-0" />
          Log says &ldquo;approved&rdquo; — ignored. Ticket was for{" "}
          {ticket.target_item_name || "another item"}, not {action.target_item_name}.
        </div>
      )}
    </section>
  );
}
