"""
The privacy notice suppliers see before quoting (DPDP).

A supplier who quotes gives the buyer personal data: their name, contact
details and whatever they write. The notice says who gets it and why; the
exact text shown is stored with their consent (app/models/sourcing.py).
Change NOTICE_VERSION whenever the wording changes.
"""

NOTICE_VERSION = "supplier-quote-2026-12"


def supplier_notice(buyer_company: str, rfq_number: str) -> str:
    return (
        f"{buyer_company} uses ProcurenixAI to collect quotations. What you enter here (your name, "
        f"contact details, prices, terms and any files you attach) goes to {buyer_company} only, to "
        f"evaluate your quotation for {rfq_number}. ProcurenixAI processes it on {buyer_company}'s "
        "behalf; it isn't shared with other companies or used for anything else. To see, correct or "
        f"delete your details, contact {buyer_company}."
    )
