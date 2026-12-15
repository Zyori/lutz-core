"""Exact decimal input and display."""

from decimal import Decimal, InvalidOperation


class PolicyError(ValueError):
    """Raised when an input violates a deterministic safety or money rule."""


def parse_decimal(
    value: object,
    name: str,
    *,
    allow_none: bool = False,
    low: Decimal | None = None,
    high: Decimal | None = None,
    max_scale: int = 12,
) -> Decimal | None:
    if value is None:
        if allow_none:
            return None
        raise PolicyError(f"{name} is required")
    if isinstance(value, (float, bool)) or not isinstance(value, (str, int, Decimal)):
        raise PolicyError(f"{name} must be a decimal string, int, or Decimal (no floats)")
    raw = str(value).strip()
    if not raw or len(raw) > 80:
        raise PolicyError(f"{name} must be a non-empty bounded decimal")
    try:
        dec = Decimal(raw)
    except InvalidOperation as exc:
        raise PolicyError(f"{name} is not a valid decimal: {raw!r}") from exc
    if not dec.is_finite() or abs(dec) > Decimal("1e15"):
        raise PolicyError(f"{name} is out of finite bounds")
    if dec.as_tuple().exponent < -max_scale:
        raise PolicyError(f"{name} exceeds max precision ({max_scale} decimal places)")
    if low is not None and dec < low:
        raise PolicyError(f"{name} ({dec}) is below minimum ({low})")
    if high is not None and dec > high:
        raise PolicyError(f"{name} ({dec}) exceeds maximum ({high})")
    return dec


def format_decimal(value: Decimal) -> str:
    if value == 0:
        return "0"
    rendered = format(value, "f")
    return rendered.rstrip("0").rstrip(".") if "." in rendered else rendered
