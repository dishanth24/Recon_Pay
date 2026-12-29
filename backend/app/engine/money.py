from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

MILLI_SCALE = 1000
PAISE_PER_RUPEE = 100


def round_half_up_div(numerator: int, denominator: int) -> int:
    """Exact non-negative integer division with ROUND_HALF_UP."""
    if denominator <= 0:
        raise ValueError("Denominator must be positive.")
    if numerator < 0:
        raise ValueError("Numerator must be non-negative.")
    return (numerator + denominator // 2) // denominator


def parse_rupees_to_paise(raw: str | int | float | Decimal, *, allow_zero: bool = False) -> int:
    """Parse rupee input strictly into integer paise (max 2 decimal places)."""
    if isinstance(raw, bool):
        raise ValueError("Enter a valid rupee amount.")
    text = str(raw).strip()
    if not text:
        raise ValueError("Amount is required.")
    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("Enter a valid number for amount.") from exc
    if not dec.is_finite():
        raise ValueError("Enter a finite rupee amount.")
    if dec < 0 or (dec == 0 and not allow_zero):
        raise ValueError("Amount must be greater than zero.")
    paise = (dec * PAISE_PER_RUPEE).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    return int(paise)


def parse_quantity_to_milli(raw: str | int | float | Decimal) -> int:
    """Parse quantity strictly into integer milli-units (1000 = 1.000)."""
    if isinstance(raw, bool):
        raise ValueError("Enter a valid quantity.")
    text = str(raw).strip()
    if not text:
        raise ValueError("Quantity is required.")
    try:
        dec = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError("Enter a valid number for quantity.") from exc
    if not dec.is_finite():
        raise ValueError("Enter a finite quantity.")
    if dec <= 0:
        raise ValueError("Quantity must be greater than zero.")
    milli = (dec * MILLI_SCALE).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    if milli <= 0:
        raise ValueError("Quantity is too small (minimum 0.001).")
    return int(milli)


def line_subtotal_paise(unit_price_paise: int, quantity_milli: int) -> int:
    if unit_price_paise < 0 or quantity_milli <= 0:
        raise ValueError("Invalid price or quantity for line calculation.")
    return round_half_up_div(unit_price_paise * quantity_milli, MILLI_SCALE)


def format_paise_inr(paise: int) -> str:
    sign = "-" if paise < 0 else ""
    abs_paise = abs(paise)
    rupees, rem = divmod(abs_paise, 100)
    if rem == 0:
        return f"{sign}₹{rupees}"
    return f"{sign}₹{rupees}.{rem:02d}"
