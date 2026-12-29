"""Pure multi-domain order repricing engine (no DB, no AI, no domain branches).

Calculation order (AGENTS.md):
  1. lines (sum of rounded integer paise line subtotals)
  2. discounts (applied sequentially in listed order)
  3. fees (fixed paise or percent bps of post-discount subtotal)
  4. tax (exclusive, added on top of discounted subtotal + taxable fees)

Rounding: ROUND_HALF_UP once per step, in integer paise.
"""

from typing import Any

from app.engine.money import round_half_up_div

BPS_SCALE = 10000


def reprice_order(
    *,
    line_subtotals_paise: list[int],
    discount_steps: list[dict[str, Any]] | None = None,
    fee_steps: list[dict[str, Any]] | None = None,
    tax_rate_bps: int = 0,
    fees_are_taxed: bool = False,
) -> dict[str, int]:
    subtotal = sum(max(0, int(v)) for v in line_subtotals_paise)
    running = subtotal
    total_discount = 0

    for step in discount_steps or []:
        if running <= 0:
            break
        kind = step.get("kind")
        if kind == "percent":
            bps = max(0, int(step.get("rate_bps", 0)))
            disc = round_half_up_div(running * bps, BPS_SCALE)
        elif kind == "fixed_paise":
            disc = max(0, int(step.get("amount_paise", 0)))
        else:
            raise ValueError(f"Unsupported discount kind: {kind}")
        disc = min(disc, running)
        total_discount += disc
        running -= disc

    discounted_subtotal = running
    total_fees = 0
    taxable_fees = 0

    for step in fee_steps or []:
        kind = step.get("kind")
        if kind == "percent":
            bps = max(0, int(step.get("rate_bps", 0)))
            fee = round_half_up_div(discounted_subtotal * bps, BPS_SCALE)
        elif kind == "fixed_paise":
            fee = max(0, int(step.get("amount_paise", 0)))
        else:
            raise ValueError(f"Unsupported fee kind: {kind}")
        total_fees += fee
        fee_taxable = step.get("taxable", fees_are_taxed)
        if fee_taxable and fees_are_taxed:
            taxable_fees += fee

    tax_basis = discounted_subtotal + (taxable_fees if fees_are_taxed else 0)
    tax = round_half_up_div(tax_basis * max(0, int(tax_rate_bps)), BPS_SCALE)
    total = discounted_subtotal + total_fees + tax

    return {
        "subtotal_paise": subtotal,
        "discount_paise": total_discount,
        "fee_paise": total_fees,
        "tax_paise": tax,
        "total_paise": total,
    }
