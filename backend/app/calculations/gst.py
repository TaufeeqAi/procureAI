"""
GST on a quote: how the tax splits, and what to check when a quote arrives.

**Split.** Within one state (supplier and place of supply alike) GST is
charged as CGST + SGST, half each; across states as IGST. The total is the
same either way, so the split is computed from the total `tax_amount` that
app/calculations/pricing.py already produces, and the halves always add up
to it exactly.

**Checks.** The supplier states the HSN code and rate. We don't hold the
whole GST rate schedule; instead a quote is flagged for the buyer's review
when its rate isn't a current GST rate, or differs from the usual rate for
a few HSN headings common in engineered goods. A flag is a prompt to look,
never a rejection: exemptions and rate changes exist, and the buyer decides.
"""

from dataclasses import dataclass
from typing import Literal

# Current GST rates on goods, after the September 2025 rationalisation.
GST_RATES: frozenset[float] = frozenset({0, 0.1, 0.25, 1.5, 3, 5, 18, 40})

# The usual rate for headings common in engineering procurement. Checked,
# not authoritative: see the module docstring.
USUAL_RATE_BY_HEADING: dict[str, float] = {
    "7318": 18,  # screws, bolts, nuts, washers
    "7325": 18,  # cast articles of iron or steel
    "7326": 18,  # other articles of iron or steel
    "8481": 18,  # valves and taps
    "8482": 18,  # ball and roller bearings
    "8483": 18,  # transmission shafts, bearing housings, gears, gearboxes, couplings
    "8484": 18,  # gaskets and seals
    "8501": 18,  # electric motors and generators
    "8504": 18,  # transformers and converters
    "8536": 18,  # switches, relays, connectors
    "8544": 18,  # insulated wire and cable
}

GstKind = Literal["INTRA_STATE", "INTER_STATE"]


@dataclass(frozen=True, slots=True)
class GstSplit:
    kind: GstKind | None  # None when either state is unknown
    cgst: float
    sgst: float
    igst: float


def split_gst(tax_amount: float, supplier_state: str | None, delivery_state: str | None) -> GstSplit:
    if not supplier_state or not delivery_state:
        return GstSplit(kind=None, cgst=0, sgst=0, igst=0)
    if supplier_state == delivery_state:
        half = tax_amount / 2
        return GstSplit(kind="INTRA_STATE", cgst=half, sgst=tax_amount - half, igst=0)
    return GstSplit(kind="INTER_STATE", cgst=0, sgst=0, igst=tax_amount)


@dataclass(frozen=True, slots=True)
class QuoteCheck:
    code: str
    message: str
    # "warning" sends the quote for the buyer's review; "info" is only shown.
    severity: Literal["warning", "info"]

    def as_dict(self) -> dict:
        return {"code": self.code, "message": self.message, "severity": self.severity}


def _rate(value: float) -> str:
    return f"{value:g}%"


def check_quote(
    *,
    hsn_code: str | None,
    gst_rate: float,
    quantity: int,
    requested_quantity: int,
    unit: str,
    supplier_state: str | None,
    delivery_state: str | None,
) -> list[QuoteCheck]:
    checks: list[QuoteCheck] = []
    if gst_rate not in GST_RATES:
        checks.append(
            QuoteCheck(
                "gst_rate_unusual",
                f"{_rate(gst_rate)} isn't a current GST rate on goods; check the rate with the supplier.",
                "warning",
            )
        )
    elif hsn_code:
        usual = USUAL_RATE_BY_HEADING.get(hsn_code[:4])
        if usual is not None and usual != gst_rate:
            checks.append(
                QuoteCheck(
                    "gst_rate_differs",
                    f"GST on HSN {hsn_code[:4]} is usually {_rate(usual)}, not {_rate(gst_rate)}.",
                    "warning",
                )
            )
    if quantity != requested_quantity:
        checks.append(
            QuoteCheck(
                "quantity_differs",
                f"Quoted for {quantity:,} {unit}; the RFQ asked for {requested_quantity:,}.",
                "warning",
            )
        )
    if not supplier_state or not delivery_state:
        missing = "supplier's state" if not supplier_state else "delivery state"
        checks.append(
            QuoteCheck(
                "gst_split_unknown",
                f"The {missing} isn't known, so CGST + SGST or IGST can't be shown.",
                "info",
            )
        )
    return checks


def needs_review(checks: list[dict]) -> bool:
    return any(check.get("severity") == "warning" for check in checks)
