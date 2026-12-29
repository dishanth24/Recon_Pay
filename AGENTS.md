# ReconPay: every overcharge, returned (read before every task)
Team Phoenix, NEXITH '26, FinTech. An AI shop agent applied a ticket to the wrong product
(ticket: Premium Tea -> Rs 140; agent changed Tomatoes Rs 100 -> Rs 140 per kg).
The price is restored, but buyers are still overcharged. ReconPay goes from a vague
complaint to audited, human-approved refunds.
Principle: AI where there is judgement, code where there is money.

## Stack
frontend/: React + Vite + TypeScript + Tailwind + Framer Motion
backend/: Python FastAPI + SQLAlchemy + pytest
DB: SQLite locally; hosted Postgres through DATABASE_URL on Vercel (SQLite does not persist there)
AI: Gemini API (provider behind one file). Plain Python orchestration.
Deploy: two Vercel projects (frontend, backend). Use polling, not websockets.

## Parts
1. Investigator (LLM): compares tickets with agent action log; returns JSON with
   wrong product, old/wrong price, time window, cited ticket and log IDs.
   Code verifies every cited ID and price exists. The agent log saying "approved" is not proof.
2. Tracer (code): order items of that product paid at the wrong price, created at or after
   the error start. Includes old carts placed after the rollback. Skip cancelled orders.
   Genuine price rises with a matching ticket are never included.
3. Planner (code): refund = paid - (correct unit price x quantity) - previous refunds
   for this error. Never negative, never above refundable balance. Unclear -> human.
4. Auditor: separate code recomputes totals (must not import planner); LLM challenges the
   evidence. Output PASS, REJECT or REVIEW. LLM can never turn a code REJECT into PASS.
5. Executor (code): only after manager approval of an audited plan. Recheck at execution.
   Simulated wallet only. Unique (order_item_id, incident_id); double click pays once.

## Data rules
Money is integer paise. Approval stores plan hash; a changed plan needs new approval.
Approval needs a manager PIN checked on the server. Every step writes an audit log.
Never send customer names or phone numbers to the AI. Keys only in environment variables.
Public shop collects a display name only.
If the AI call fails or times out, use a saved response and show a "cached" badge.

## UI/UX (main goal)
Screens: /shop (mobile, reached by QR), /control (price change and rollback),
/incident (war room), /me (customer refund notice), reset-demo button.
War room: complaint box; a live 8-step pipeline rail (Complaint, Investigate, Trace,
Calculate, Audit, Approve, Refund, Confirm); evidence cards showing ticket vs action side
by side with the wrong product highlighted; order "ripple" view where affected orders light
red, excluded ones fade with the reason; big counter "Still owed to customers" that counts
down to 0 as refunds are confirmed; hold-to-approve button showing the exact amount.
Every row has a "Why this amount?" breakdown.
Style: dark calm base, red = owed, green = returned, amber = review, always with text or icon.
Readable on a projector. Loading, empty, error states. Respect reduced motion.

## Quality
Tests first for tracer, planner, auditor, executor. sample-data/demo.json must give
exactly its expected values. One phase at a time; run tests, then stop for review.

## No hardcoding (strict)
Every result is computed from database data. Never hardcode Tomato, Tea, 100, 140, 240,
order numbers or the incident ID outside seed data and tests.
The user can add or edit products and prices, write their own work ticket, choose which
product and price the agent wrongly changes, place any quantity of orders, cancel orders,
add partial refunds, and type the complaint in their own words.
Reject invalid input with a clear message (empty, text in number fields, zero or negative).
If the new price is lower than correct, or nothing was affected, show "Rs 0 owed" and why.
If the complaint is unclear or matches several incidents, ask or send to REVIEW; never guess.
Allow decimal kg; calculate in integer grams and paise, round half up to the nearest paisa.
Tests: besides demo.json, run at least 500 random scenarios (products, prices, quantities,
timings, cancellations, partial refunds) against a separately written expected calculation.

## Multi-domain design (overrides product-only wording above; read DOMAINS.md)
One engine, many domains. A domain pack is JSON config: labels, unit, sample items,
sample orders, ticket and complaint. No domain-specific branches in engine code.
An order holds: customer, time, lines (item, quantity, unit price), discounts, fees,
tax rate, amount paid, previous refunds, status, payment reference.
Correct pricing rules are versioned. The agent's mistake is a change to one or more rules.
Engine: correct_total = price the order again under the approved rules;
owed = max(0, paid - correct_total - previous refunds), capped at refundable balance.
Tracer: any order affected by the wrong rule, not only a matching product price.
Supported error types (build and test in this order):
1 wrong unit price/rate  2 discount or coupon missed or wrong  3 wrong fee
4 wrong tax rate  5 duplicate charge (same order and payment purpose)
Anything else, or missing data needed to recalculate -> REVIEW with the reason.
Order of calculation: lines, then discount, then fees, then tax; each pack states
whether fees are taxed. Round once per step, half up, in paise.
UI: domain switcher, "Custom" pack where the user names items and units, and CSV upload
of items and orders with validation and a downloadable template.
Each error type needs random tests in at least two different packs.

## Confirmed decisions
### Scope (deadline: 28th evening)
- Phase A (must work end to end first): Grocery pack, error type 1, full 8-step flow.
- Phase B: error type 2, then Ecommerce and Restaurant packs, and Custom pack.
- Phase C (only if A and B pass all tests): error types 3-5, CSV upload, remaining packs.
- Keep tables and routes as small as possible; merge where safe. Build only what the
  current phase needs without blocking later phases.

### Safety
- One incident per agent action (enforced in DB with a unique constraint).
- Never refund the same mistake twice, even across incidents: subtract all earlier
  refunds and enforce it with a DB unique constraint.
- Remove display-name lookup. `/me` uses a random token only.
- Manager PIN, checked on the server, is required for: approve, execute, reset,
  all `/control` changes, order cancel/refund/duplicate-charge, and reading all
  orders or incidents. Only `/shop` and a customer's own `/me/{token}` stay public.

### Clarifications
1. Project files (`frontend/`, `backend/`, `domain-packs/`) live inside `Reconpay/`.
2. Grocery pack defaults: no tax, no fees, no discounts (matching `sample-data/demo.json`).
3. Prior/manual refunds carry an `applies_to_error` flag (default `true` for demo order #4).
4. Use `dedup_key` for idempotency across line-, order-, and payment-level errors
   (alongside partial unique `(incident_id, order_item_id)` when `order_item_id` is set).
5. Calculation semantics: percent fees apply on post-discount subtotal; tax is exclusive
   (added on top); discounts apply sequentially in listed order; re-check coupon
   eligibility on reprice; reprice the whole order under approved rules.
6. No `genuine_rise` boolean logic in engine code; genuine rises are proven solely by
   matching approved work ticket + pricing rule version.
7. `/shop` includes a "saved cart" checkout flow to reproduce old carts placed after rollback.
8. War room uses a hold-to-approve button, then a separate Execute button.
9. Manager PIN applies to all protected actions listed in Safety above.
10. `/me` lookup is random token only (no display-name lookup).
11. Pipeline steps run synchronously per request with bounded AI timeouts and cached fallback
    (safe for Vercel serverless).
12. INR (integer paise) only.

### Additional approved rules
13. Saved carts must be server-controlled: saving a cart creates a server-side record (or
    HMAC-signed cart ID) locking the item prices, quantities, and timestamp on the server.
    Checkout sends only that signed cart ID — never accept prices or `pricing_snapshot_at`
    from the browser. Include a test proving a tampered cart is rejected.
14. Every `reconpay_executor` payout must have a non-null `agent_action_id` (enforced by a DB
    check constraint) so the cross-incident duplicate-refund unique constraint can never be
    skipped. Phase A Grocery seed includes Tomato, Premium Tea, and Rice.
