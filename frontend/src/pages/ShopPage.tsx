import { useCallback, useEffect, useMemo, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import {
  AlertTriangle,
  Bookmark,
  CheckCircle2,
  Clock,
  Loader2,
  Minus,
  Plus,
  RefreshCw,
  Search,
  ShoppingBag,
  Trash2,
  User,
  X,
} from "lucide-react";
import {
  api,
  ApiError,
  type CatalogItem,
  type CustomerSession,
  type OrderConfirmation,
  type SavedCartResponse,
} from "../api/client";
import { AppShell } from "../components/AppShell";
import { BubbleButton } from "../components/BubbleButton";
import { CATEGORIES, CategoryIcon } from "../components/CategoryIcon";
import { StatusBadge } from "../components/StatusBadge";
import { useToast } from "../components/Toast";
import { formatINR, formatQty, formatTime, parsePositiveInput } from "../utils/format";
import { fuzzyScore } from "../utils/fuzzy";

const CUSTOMER_KEY = "reconpay_customer_session";
const SAVED_CART_KEY = "reconpay_saved_cart";

function loadStored<T>(key: string): T | null {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : null;
  } catch {
    return null;
  }
}

export default function ShopPage() {
  const { pushToast } = useToast();
  const [searchParams] = useSearchParams();
  const [customer, setCustomer] = useState<CustomerSession | null>(() =>
    loadStored<CustomerSession>(CUSTOMER_KEY)
  );
  const [nameInput, setNameInput] = useState("");
  const [nameError, setNameError] = useState<string | null>(null);
  const [signingIn, setSigningIn] = useState(false);

  const [packName, setPackName] = useState("ReconPay Store");
  const [items, setItems] = useState<CatalogItem[]>([]);
  const [activeCategory, setActiveCategory] = useState<string>("All");
  const [searchQuery, setSearchQuery] = useState<string>(() => searchParams.get("q") || "");
  const [loading, setLoading] = useState(true);
  const [catalogError, setCatalogError] = useState<string | null>(null);

  const [qtyDrafts, setQtyDrafts] = useState<Record<number, string>>({});
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState<"order" | "save" | "checkout_saved" | null>(null);

  const [savedCart, setSavedCart] = useState<SavedCartResponse | null>(() =>
    loadStored<SavedCartResponse>(SAVED_CART_KEY)
  );
  const [confirmation, setConfirmation] = useState<OrderConfirmation | null>(null);

  const loadCatalog = useCallback(async () => {
    setLoading(true);
    setCatalogError(null);
    try {
      const data = await api.getCatalog();
      setPackName(data.pack.name);
      setItems(data.items);
    } catch (err) {
      setCatalogError(err instanceof ApiError ? err.message : "Could not load store.");
    } finally {
      setLoading(false);
    }
  }, []);

  const clearSession = useCallback(
    (reason?: string) => {
      localStorage.removeItem(CUSTOMER_KEY);
      localStorage.removeItem(SAVED_CART_KEY);
      setCustomer(null);
      setSavedCart(null);
      setConfirmation(null);
      setQtyDrafts({});
      if (reason) pushToast("amber", reason);
    },
    [pushToast]
  );

  // Verify stored customer token is still valid (auto-clears after Reset Demo!).
  useEffect(() => {
    if (!customer) return;
    let active = true;
    api.checkCustomer(customer.public_token).catch((err) => {
      if (active && err instanceof ApiError && err.status === 404) {
        clearSession("Session reset — enter your name");
      }
    });
    return () => {
      active = false;
    };
  }, [customer, clearSession]);

  useEffect(() => {
    void loadCatalog();
  }, [loadCatalog]);

  async function handleJoin(e: FormEvent) {
    e.preventDefault();
    const cleaned = nameInput.trim();
    if (!cleaned) {
      setNameError("Enter a display name.");
      return;
    }
    setSigningIn(true);
    setNameError(null);
    try {
      const session = await api.createCustomer(cleaned);
      localStorage.setItem(CUSTOMER_KEY, JSON.stringify(session));
      setCustomer(session);
      setNameInput("");
      pushToast("green", `Welcome, ${session.display_name}`);
    } catch (err) {
      setNameError(err instanceof ApiError ? err.message : "Could not start.");
    } finally {
      setSigningIn(false);
    }
  }

  function stepQty(itemId: number, delta: number) {
    setActionError(null);
    setQtyDrafts((prev) => {
      const current = Number(prev[itemId] || "0");
      const next = Math.max(
        0,
        Math.round(((Number.isFinite(current) ? current : 0) + delta) * 1000) / 1000
      );
      if (next === 0) {
        const copy = { ...prev };
        delete copy[itemId];
        return copy;
      }
      return { ...prev, [itemId]: String(next) };
    });
  }

  const visibleItems = useMemo(() => {
    const inCat =
      activeCategory === "All"
        ? items
        : items.filter((i) => (i.category || "Grocery") === activeCategory);
    const q = searchQuery.trim();
    if (!q) return inCat;
    return inCat
      .map((item) => ({ item, score: fuzzyScore(q, item.name, `${item.category} ${item.unit}`) }))
      .filter((x) => x.score > 0)
      .sort((a, b) => b.score - a.score)
      .map((x) => x.item);
  }, [items, activeCategory, searchQuery]);

  const cartSummary = useMemo(() => {
    const lines: { item: CatalogItem; rawQty: string; subtotalPaise: number }[] = [];
    let validationError: string | null = null;
    for (const item of items) {
      const raw = (qtyDrafts[item.id] ?? "").trim();
      if (!raw) continue;
      const parsed = parsePositiveInput(raw, item.name);
      if (parsed.error || parsed.value === null) {
        validationError = parsed.error;
        continue;
      }
      const milli = Math.round(parsed.value * 1000);
      if (milli <= 0) {
        validationError = `Min 0.001 ${item.unit}`;
        continue;
      }
      const subtotalPaise = Math.floor((item.unit_price_paise * milli + 500) / 1000);
      lines.push({ item, rawQty: raw, subtotalPaise });
    }
    return {
      lines,
      totalPaise: lines.reduce((sum, l) => sum + l.subtotalPaise, 0),
      validationError,
    };
  }, [items, qtyDrafts]);

  async function handlePlaceOrder() {
    if (!customer) return;
    if (cartSummary.validationError) {
      setActionError(cartSummary.validationError);
      return;
    }
    if (cartSummary.lines.length === 0) {
      setActionError("Add an item first.");
      return;
    }
    setBusy("order");
    setActionError(null);
    setConfirmation(null);
    try {
      const order = await api.placeOrder(
        customer.public_token,
        cartSummary.lines.map((l) => ({ item_id: l.item.id, quantity: l.rawQty }))
      );
      setConfirmation(order);
      setQtyDrafts({});
      pushToast("green", `Order ${order.order_number} placed`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        clearSession("Session reset — enter your name");
        return;
      }
      setActionError(err instanceof ApiError ? err.message : "Order failed.");
    } finally {
      setBusy(null);
    }
  }

  async function handleSaveCart() {
    if (cartSummary.validationError) {
      setActionError(cartSummary.validationError);
      return;
    }
    if (cartSummary.lines.length === 0) {
      setActionError("Add an item first.");
      return;
    }
    setBusy("save");
    setActionError(null);
    setConfirmation(null);
    try {
      const saved = await api.saveCart(
        cartSummary.lines.map((l) => ({ item_id: l.item.id, quantity: l.rawQty }))
      );
      localStorage.setItem(SAVED_CART_KEY, JSON.stringify(saved));
      setSavedCart(saved);
      setQtyDrafts({});
      pushToast("amber", "Cart price locked");
    } catch (err) {
      setActionError(err instanceof ApiError ? err.message : "Could not save cart.");
    } finally {
      setBusy(null);
    }
  }

  async function handleCheckoutSavedCart() {
    if (!customer || !savedCart) return;
    setBusy("checkout_saved");
    setActionError(null);
    setConfirmation(null);
    try {
      const order = await api.checkoutSavedCart(customer.public_token, savedCart.cart_token);
      setConfirmation(order);
      localStorage.removeItem(SAVED_CART_KEY);
      setSavedCart(null);
      pushToast("green", `Saved cart checked out`);
    } catch (err) {
      if (err instanceof ApiError && err.status === 404) {
        clearSession("Session reset — enter your name");
        return;
      }
      setActionError(err instanceof ApiError ? err.message : "Checkout failed.");
    } finally {
      setBusy(null);
    }
  }

  return (
    <AppShell>
      <div className="mx-auto max-w-3xl px-4 pb-36 pt-6 sm:px-6 sm:pt-8">
        <header className="mb-6 flex items-center justify-between gap-3">
          <div>
            <p className="text-[11px] font-bold uppercase tracking-[0.2em] text-[#FF4F17]">
              Store · {packName}
            </p>
            <h1 className="font-display text-3xl font-black tracking-tight text-[#1A1A1C]">
              Shop
            </h1>
          </div>
          <div className="flex items-center gap-2">
            {customer && (
              <button
                type="button"
                onClick={() => clearSession("Switched shopper — enter a name")}
                title="Tap to switch name"
                className="inline-flex items-center gap-1.5 rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] px-3 py-1.5 text-xs font-bold text-[#1A1A1C] transition hover:border-[#FF4F17]"
              >
                <User className="h-3.5 w-3.5 text-[#059669]" />
                {customer.display_name}
                <span className="text-[10px] font-medium text-[#5A5854]">Switch</span>
              </button>
            )}
            <button
              type="button"
              onClick={() => void loadCatalog()}
              aria-label="Refresh prices"
              className="flex h-9 w-9 items-center justify-center rounded-full border border-[#1A1A1C]/15 bg-[#FBFAF8] text-[#1A1A1C] hover:bg-[#ECE9E2]"
            >
              <RefreshCw className={`h-4 w-4 ${loading ? "animate-spin" : ""}`} />
            </button>
          </div>
        </header>

        <div className="space-y-4">
          {!customer && (
            <section className="card-charcoal rounded-3xl p-5">
              <h2 className="font-display text-lg font-extrabold text-white">Your name</h2>
              <p className="mt-0.5 text-xs text-zinc-400">Display name only. No phone.</p>
              <form onSubmit={handleJoin} className="mt-4 flex flex-col gap-2.5 sm:flex-row">
                <input
                  type="text"
                  placeholder="e.g. Priya"
                  value={nameInput}
                  maxLength={80}
                  onChange={(e) => {
                    setNameInput(e.target.value);
                    if (nameError) setNameError(null);
                  }}
                  className="flex-1 rounded-2xl border border-white/15 bg-white/10 px-4 py-3 text-sm text-white placeholder-zinc-400"
                />
                <BubbleButton
                  type="submit"
                  disabled={signingIn}
                  className="rounded-2xl bg-[#FF4F17] px-6 py-3 text-sm font-bold text-white hover:bg-[#E6420F]"
                >
                  {signingIn && <Loader2 className="h-4 w-4 animate-spin" />}
                  Start
                </BubbleButton>
              </form>
              {nameError && <p className="mt-2 text-xs font-medium text-[#FF9B7B]">{nameError}</p>}
            </section>
          )}

          <AnimatePresence>
            {confirmation && (
              <motion.section
                initial={{ opacity: 0, y: -8 }}
                animate={{ opacity: 1, y: 0 }}
                exit={{ opacity: 0, y: -8 }}
                className="rounded-3xl border-2 border-[#059669] bg-[#E7F7F0] p-4"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <CheckCircle2 className="h-5 w-5 text-[#059669]" />
                    <div>
                      <p className="font-mono text-sm font-extrabold text-[#1A1A1C]">
                        {confirmation.order_number} · {formatINR(confirmation.paid_paise)}
                      </p>
                      <p className="text-xs font-medium text-[#046C4E]">
                        {confirmation.from_saved_cart ? "Saved cart order" : "Order confirmed"}
                      </p>
                    </div>
                  </div>
                  <Link
                    to={confirmation.me_path}
                    className="rounded-full bg-[#059669] px-3.5 py-1.5 text-xs font-bold text-white"
                  >
                    Open Wallet →
                  </Link>
                </div>
              </motion.section>
            )}
          </AnimatePresence>

          {savedCart && (
            <section className="rounded-3xl border-2 border-[#D97706]/60 bg-[#FEF4E2] p-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Bookmark className="h-4 w-4 text-[#9A5204]" />
                  <span className="text-sm font-extrabold text-[#9A5204]">Saved Cart</span>
                  <StatusBadge tone="amber" icon={<Clock className="h-3 w-3" />}>
                    {formatTime(savedCart.pricing_snapshot_at)}
                  </StatusBadge>
                </div>
                <button
                  type="button"
                  aria-label="Discard saved cart"
                  onClick={() => {
                    localStorage.removeItem(SAVED_CART_KEY);
                    setSavedCart(null);
                  }}
                  className="rounded-lg p-1.5 text-[#9A5204] hover:bg-[#D97706]/15"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </div>
              <ul className="mt-3 space-y-1 text-xs font-medium text-[#1A1A1C]">
                {savedCart.items.map((line, i) => (
                  <li key={i} className="flex justify-between">
                    <span>
                      {line.item_name} · {formatQty(line.quantity_milli, line.unit)}
                    </span>
                    <span className="font-mono font-bold">{formatINR(line.line_subtotal_paise)}</span>
                  </li>
                ))}
              </ul>
              <div className="mt-3 flex items-center justify-between gap-2 border-t border-[#D97706]/25 pt-3">
                <span className="font-mono text-base font-extrabold text-[#1A1A1C]">
                  {formatINR(savedCart.subtotal_paise)}
                </span>
                <BubbleButton
                  type="button"
                  disabled={!customer || busy !== null}
                  onClick={() => void handleCheckoutSavedCart()}
                  className="rounded-xl bg-[#D97706] px-4 py-2 text-xs font-bold text-white disabled:opacity-45"
                >
                  {busy === "checkout_saved" && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  Checkout Saved
                </BubbleButton>
              </div>
            </section>
          )}

          {actionError && (
            <div
              role="alert"
              className="flex items-center gap-2 rounded-2xl bg-[#FFF0EB] px-4 py-3 text-xs font-bold text-[#C83509]"
            >
              <AlertTriangle className="h-4 w-4 shrink-0" />
              <span>{actionError}</span>
            </div>
          )}

          {loading && (
            <div className="space-y-3" aria-label="Loading">
              {[1, 2, 3].map((n) => (
                <div key={n} className="h-24 animate-pulse rounded-3xl bg-[#ECE9E2]" />
              ))}
            </div>
          )}

          {!loading && catalogError && (
            <div className="card-soft rounded-3xl p-8 text-center">
              <AlertTriangle className="mx-auto mb-2 h-6 w-6 text-[#FF4F17]" />
              <p className="text-sm font-semibold text-[#1A1A1C]">{catalogError}</p>
              <button
                type="button"
                onClick={() => void loadCatalog()}
                className="mt-3 rounded-xl bg-[#1A1A1C] px-4 py-2 text-xs font-bold text-white"
              >
                Retry
              </button>
            </div>
          )}

          {!loading && !catalogError && (
            <section className="space-y-3">
              {/* Instant typo-tolerant search */}
              <div className="relative">
                <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-[#5A5854]" />
                <input
                  type="text"
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  placeholder="Search 120+ items (typos OK)"
                  aria-label="Search store items"
                  className="w-full rounded-2xl border border-[#1A1A1C]/15 bg-[#FBFAF8] py-3 pl-10 pr-10 text-sm font-medium text-[#1A1A1C] placeholder-[#8E8A82]"
                />
                {searchQuery && (
                  <button
                    type="button"
                    aria-label="Clear search"
                    onClick={() => setSearchQuery("")}
                    className="absolute right-3 top-1/2 -translate-y-1/2 rounded-full p-1 text-[#5A5854] hover:bg-[#ECE9E2]"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                )}
              </div>

              {/* 6 Category Tabs + All */}
              <div className="flex gap-1.5 overflow-x-auto pb-1 sm:flex-wrap sm:overflow-visible">
                {CATEGORIES.map((cat) => {
                  const active = activeCategory === cat;
                  return (
                    <button
                      key={cat}
                      type="button"
                      onClick={() => setActiveCategory(cat)}
                      className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-bold transition ${
                        active
                          ? "bg-[#1A1A1C] text-white"
                          : "border border-[#1A1A1C]/12 bg-[#FBFAF8] text-[#5A5854] hover:text-[#1A1A1C]"
                      }`}
                    >
                      {cat !== "All" && <CategoryIcon category={cat} className="h-3.5 w-3.5" />}
                      {cat}
                    </button>
                  );
                })}
              </div>

              <div className="flex items-center justify-between text-[11px] font-bold uppercase tracking-wider text-[#5A5854]">
                <span>{visibleItems.length} items</span>
                {searchQuery && <span>Fuzzy match</span>}
              </div>

              {visibleItems.length === 0 ? (
                <div className="card-soft rounded-3xl p-8 text-center">
                  <ShoppingBag className="mx-auto mb-2 h-7 w-7 text-[#5A5854]" />
                  <p className="text-sm font-bold text-[#1A1A1C]">
                    No match for &ldquo;{searchQuery}&rdquo;
                  </p>
                  <p className="mt-1 text-xs text-[#5A5854]">
                    Add it in Control with a price and it appears here immediately.
                  </p>
                  <Link
                    to={`/control?add=${encodeURIComponent(searchQuery)}`}
                    className="mt-3 inline-flex rounded-full bg-[#1A1A1C] px-4 py-2 text-xs font-bold text-white hover:bg-[#FF4F17]"
                  >
                    Add in Control →
                  </Link>
                </div>
              ) : (
                <div className="grid gap-3 sm:grid-cols-2">
                  {visibleItems.map((item) => {
                    const raw = qtyDrafts[item.id] ?? "";
                    const isAgent = item.rule_source === "agent";
                    return (
                      <article
                        key={item.id}
                        className={`rounded-3xl p-4 ${
                          isAgent
                            ? "border-2 border-[#FF4F17] bg-[#FBFAF8]"
                            : "card-soft"
                        }`}
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="flex items-start gap-2.5">
                            <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-[#ECE9E2] text-[#1A1A1C]">
                              <CategoryIcon category={item.category || "Grocery"} className="h-4 w-4" />
                            </span>
                            <div>
                              <h3 className="text-sm font-extrabold leading-tight text-[#1A1A1C]">
                                {item.name}
                              </h3>
                              <p className="mt-0.5 font-mono text-sm font-bold text-[#1A1A1C]">
                                {formatINR(item.unit_price_paise)}
                                <span className="font-sans text-[11px] font-medium text-[#5A5854]">
                                  {" "}
                                  / {item.unit}
                                </span>
                              </p>
                            </div>
                          </div>
                          {isAgent && <StatusBadge tone="orange">Updated</StatusBadge>}
                          {item.rule_source === "rollback" && (
                            <StatusBadge tone="green">Restored</StatusBadge>
                          )}
                        </div>

                        <div className="mt-3 flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5">
                            <button
                              type="button"
                              aria-label={`Decrease ${item.name}`}
                              onClick={() => stepQty(item.id, -0.5)}
                              className="flex h-9 w-9 items-center justify-center rounded-xl border border-[#1A1A1C]/15 bg-[#ECE9E2] text-[#1A1A1C] active:scale-95"
                            >
                              <Minus className="h-3.5 w-3.5" />
                            </button>
                            <input
                              type="text"
                              inputMode="decimal"
                              aria-label={`${item.name} quantity`}
                              placeholder="0"
                              value={raw}
                              onChange={(e) => {
                                setActionError(null);
                                setQtyDrafts((prev) => ({ ...prev, [item.id]: e.target.value }));
                              }}
                              className="w-16 rounded-xl border border-[#1A1A1C]/15 bg-white px-2 py-2 text-center font-mono text-xs font-bold text-[#1A1A1C]"
                            />
                            <button
                              type="button"
                              aria-label={`Increase ${item.name}`}
                              onClick={() => stepQty(item.id, 0.5)}
                              className="flex h-9 w-9 items-center justify-center rounded-xl bg-[#1A1A1C] text-white active:scale-95 hover:bg-[#FF4F17]"
                            >
                              <Plus className="h-3.5 w-3.5" />
                            </button>
                          </div>
                          <span className="text-[10px] font-bold uppercase tracking-wider text-[#5A5854]">
                            {item.category}
                          </span>
                        </div>
                      </article>
                    );
                  })}
                </div>
              )}
            </section>
          )}

          {/* Tactile checkout bar — sits cleanly above bottom nav on 360/390/430px phones */}
          <section className="card-charcoal sticky bottom-[72px] z-20 rounded-3xl p-3.5 sm:p-4 md:bottom-6">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-xs font-bold uppercase tracking-wider text-zinc-400">
                {cartSummary.lines.length} selected
              </span>
              <span className="font-mono text-2xl font-extrabold text-white tabular-nums">
                {formatINR(cartSummary.totalPaise)}
              </span>
            </div>
            {cartSummary.validationError && (
              <p className="mb-2 text-xs font-medium text-[#FF9B7B]">{cartSummary.validationError}</p>
            )}
            <div className="grid grid-cols-2 gap-2.5">
              <BubbleButton
                type="button"
                disabled={busy !== null || cartSummary.lines.length === 0 || !!cartSummary.validationError}
                onClick={() => void handleSaveCart()}
                className="rounded-2xl border border-white/15 bg-white/10 px-3 py-3 text-xs font-bold text-white hover:bg-white/20 disabled:opacity-40 sm:text-sm"
              >
                {busy === "save" ? <Loader2 className="h-4 w-4 animate-spin" /> : <Bookmark className="h-4 w-4 text-[#FBBF24]" />}
                Save Cart
              </BubbleButton>
              <BubbleButton
                type="button"
                disabled={
                  !customer ||
                  busy !== null ||
                  cartSummary.lines.length === 0 ||
                  !!cartSummary.validationError
                }
                onClick={() => void handlePlaceOrder()}
                className="rounded-2xl bg-[#FF4F17] px-3 py-3 text-xs font-bold text-white hover:bg-[#E6420F] disabled:opacity-40 sm:text-sm"
              >
                {busy === "order" && <Loader2 className="h-4 w-4 animate-spin" />}
                Pay Now
              </BubbleButton>
            </div>
          </section>
        </div>
      </div>
    </AppShell>
  );
}
