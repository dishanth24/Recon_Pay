import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Download,
  Wallet,
} from "lucide-react";
import { api, ApiError, type CustomerNoticeResponse } from "../api/client";
import { AppShell } from "../components/AppShell";
import { StatusBadge } from "../components/StatusBadge";
import { Coin3D } from "../components/TrailScenes";
import { formatDateTime, formatINR, formatQty } from "../utils/format";
import { downloadRefundReceipt } from "../utils/receipt";

export default function MePage() {
  const { token = "" } = useParams();
  const [data, setData] = useState<CustomerNoticeResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [openRefundId, setOpenRefundId] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setError(null);
    api
      .getCustomerNotice(token)
      .then((res) => {
        if (active) setData(res);
      })
      .catch((err) => {
        if (active) {
          if (err instanceof ApiError && err.status === 404) {
            try {
              const raw = localStorage.getItem("reconpay_customer_session");
              if (raw) {
                const parsed = JSON.parse(raw) as { public_token?: string };
                if (parsed.public_token === token) {
                  localStorage.removeItem("reconpay_customer_session");
                  localStorage.removeItem("reconpay_saved_cart");
                }
              }
            } catch {
              // ignore storage errors
            }
          }
          setError(err instanceof ApiError ? err.message : "Could not load wallet.");
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [token]);

  const hasReturned = (data?.total_returned_paise ?? 0) > 0;

  return (
    <AppShell trailTone={hasReturned ? "emerald" : "orange"}>
      <main className="mx-auto max-w-xl px-4 pb-12 pt-6 sm:px-6 sm:pt-8">
        <header className="mb-6">
          <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-[#059669]">
            Private Link
          </p>
          <h1 className="font-display text-3xl font-black tracking-tight text-[#1A1A1C]">
            Wallet
          </h1>
        </header>

        {loading && (
          <div className="space-y-3">
            <div className="h-44 animate-pulse rounded-3xl bg-[#ECE9E2]" />
            <div className="h-28 animate-pulse rounded-3xl bg-[#ECE9E2]" />
          </div>
        )}

        {!loading && error && (
          <div className="card-soft rounded-3xl p-8 text-center">
            <AlertTriangle className="mx-auto mb-2 h-7 w-7 text-[#FF4F17]" />
            <h2 className="font-display text-lg font-bold text-[#1A1A1C]">
              Link not found
            </h2>
            <p className="mt-1 text-xs text-[#5A5854]">{error}</p>
            <Link
              to="/shop"
              className="mt-4 inline-flex rounded-full bg-[#1A1A1C] px-5 py-2.5 text-xs font-bold text-white"
            >
              Open Shop
            </Link>
          </div>
        )}

        {!loading && data && (
          <div className="space-y-5">
            {/* Wallet Hero */}
            <section className="card-charcoal relative overflow-hidden rounded-[2rem] p-6 text-center">
              <div
                aria-hidden="true"
                className={`absolute inset-x-0 bottom-0 h-1 ${
                  hasReturned ? "trail-line-emerald trail-glow-emerald" : "bg-zinc-600"
                }`}
              />
              <div className="mx-auto flex items-center justify-center gap-2">
                {hasReturned ? (
                  <Coin3D tone="emerald" size={44} />
                ) : (
                  <Wallet className="h-8 w-8 text-zinc-400" />
                )}
              </div>
              <p className="mt-3 text-[11px] font-bold uppercase tracking-[0.22em] text-zinc-400">
                {data.display_name}
              </p>
              <p
                className={`mt-1 font-mono text-5xl font-extrabold tabular-nums ${
                  hasReturned ? "text-[#34D399]" : "text-white"
                }`}
              >
                {formatINR(data.wallet_balance_paise)}
              </p>
              {hasReturned ? (
                <div className="mt-4 inline-flex items-center gap-1.5 rounded-full bg-[#059669]/25 px-3.5 py-1 text-xs font-bold text-[#6EE7B7]">
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Refund approved and returned
                </div>
              ) : (
                <p className="mt-3 text-xs text-zinc-400">No refunds yet.</p>
              )}
              <p className="mt-3 text-[10px] text-zinc-500">Simulated wallet</p>
            </section>

            {/* Orders */}
            <section className="space-y-3">
              <h2 className="text-[11px] font-bold uppercase tracking-[0.2em] text-[#5A5854]">
                Orders ({data.orders.length})
              </h2>
              {data.orders.length === 0 ? (
                <div className="card-soft rounded-3xl p-8 text-center text-sm text-[#5A5854]">
                  No orders yet.
                </div>
              ) : (
                data.orders.map((ord) => (
                  <article
                    key={ord.id}
                    className={`rounded-3xl p-4 sm:p-5 ${
                      ord.refunded_paise > 0
                        ? "border-2 border-[#059669]/50 bg-[#FBFAF8]"
                        : "card-soft"
                    }`}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <p className="font-mono text-sm font-extrabold text-[#1A1A1C]">
                          {ord.order_number}
                        </p>
                        <p className="text-[11px] text-[#5A5854]">
                          {formatDateTime(ord.placed_at)}
                        </p>
                      </div>
                      {ord.refunded_paise > 0 ? (
                        <StatusBadge
                          tone="green"
                          icon={<CheckCircle2 className="h-3 w-3" />}
                        >
                          +{formatINR(ord.refunded_paise)}
                        </StatusBadge>
                      ) : (
                        <StatusBadge tone="slate">{ord.status}</StatusBadge>
                      )}
                    </div>

                    <ul className="mt-3 space-y-1 text-xs font-medium text-[#1A1A1C]">
                      {ord.items.map((it, idx) => (
                        <li key={idx} className="flex justify-between">
                          <span>
                            {it.name} · {formatQty(it.quantity_milli, it.unit)}
                          </span>
                          <span className="font-mono font-bold">
                            {formatINR(it.line_subtotal_paise)}
                          </span>
                        </li>
                      ))}
                    </ul>

                    {ord.refunds.length > 0 && (
                      <div className="mt-3 space-y-2">
                        {ord.refunds.map((ref) => {
                          const open = openRefundId === ref.id;
                          return (
                            <div
                              key={ref.id}
                              className="rounded-2xl bg-[#E7F7F0] p-3"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2">
                                <span className="font-mono text-xs font-extrabold text-[#046C4E]">
                                  +{formatINR(ref.amount_paise)} returned
                                </span>
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() =>
                                      downloadRefundReceipt({
                                        customerName: data.display_name,
                                        orderNumber: ord.order_number,
                                        incidentCode: ref.incident_code,
                                        amountPaise: ref.amount_paise,
                                        executedAt: ref.executed_at,
                                        breakdown: ref.breakdown,
                                      })
                                    }
                                    className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11px] font-bold text-[#1A1A1C]"
                                  >
                                    <Download className="h-3 w-3" />
                                    Receipt
                                  </button>
                                  {ref.breakdown.length > 0 && (
                                    <button
                                      type="button"
                                      onClick={() => setOpenRefundId(open ? null : ref.id)}
                                      className="inline-flex items-center gap-1 rounded-full bg-white px-2.5 py-1 text-[11px] font-bold text-[#046C4E]"
                                    >
                                      Why?
                                      {open ? (
                                        <ChevronUp className="h-3 w-3" />
                                      ) : (
                                        <ChevronDown className="h-3 w-3" />
                                      )}
                                    </button>
                                  )}
                                </div>
                              </div>
                              {open && (
                                <div className="mt-2.5 space-y-1 border-t border-[#059669]/20 pt-2 text-[11px]">
                                  {ref.breakdown.map((step, i) => (
                                    <div key={i} className="flex justify-between gap-2">
                                      <span className="text-[#1A1A1C]">{step.label}</span>
                                      <span className="font-mono font-bold text-[#046C4E]">
                                        {step.amount_paise < 0 ? "−" : ""}
                                        {formatINR(Math.abs(step.amount_paise))}
                                      </span>
                                    </div>
                                  ))}
                                </div>
                              )}
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </article>
                ))
              )}
            </section>
          </div>
        )}
      </main>
    </AppShell>
  );
}
