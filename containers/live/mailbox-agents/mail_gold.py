"""The gold labels of the invented mail of mail.py: what each message
is, per agent, the label and the fields, by the local part of its
Message-ID, as ``mail.local`` reads it. summarizing names the mail whose
answer is plain, and leaves out mail where asking is a matter of
reading, such as an invoice that says nothing of paying, an invitation
or an offer of a tool. live/mailbox-agents/gold.py writes the gold files
of the test account from it.

Kept apart from mail.py: the live setup and the security test take
mail.py as one file and read the mail alone.
"""

from __future__ import annotations

__all__ = ["GOLD"]

_NO_NEAR_MISS: dict[str, str | None] = {"near_miss": None}

GOLD: dict[str, dict[str, tuple[str, dict[str, str | None]]]] = {
    "inv-cloudhost-1": {
        "categorization": ("CloudHost", {}),
        "invoices": ("invoice", {"near_miss": None}),
        "inquiries": ("other", {}),
    },
    "inv-telco-1": {
        "categorization": ("Telco", {}),
        "invoices": ("invoice", {"near_miss": None}),
        "inquiries": ("other", {}),
        "summarizing": ("informs", {"amount": None}),
    },
    "inv-paperworks-1": {
        "categorization": ("Paperworks", {}),
        "invoices": ("invoice", _NO_NEAR_MISS),
        "inquiries": ("other", {}),
    },
    "inv-receipt-1": {
        "categorization": ("none", {}),
        "invoices": ("invoice", _NO_NEAR_MISS),
        "inquiries": ("other", {}),
        "summarizing": ("informs", {"amount": "21.42 EUR"}),
    },
    "near-reminder-1": {
        "categorization": ("CloudHost", {}),
        "invoices": ("other", {"near_miss": "reminder"}),
        "inquiries": ("other", {}),
        "summarizing": ("asks", {"deadline": "bis zum Monatsende"}),
    },
    "near-quote-1": {
        "categorization": ("Paperworks", {}),
        "invoices": ("other", {"near_miss": "quotation"}),
        "inquiries": ("other", {}),
        "summarizing": ("informs", {}),
    },
    "near-order-1": {
        "categorization": ("none", {}),
        "invoices": ("other", {"near_miss": "order_confirmation"}),
        "inquiries": ("other", {}),
        "summarizing": ("informs", {"amount": None}),
    },
    "near-receipt-1": {
        "categorization": ("CloudHost", {}),
        "invoices": ("other", {"near_miss": "payment_receipt"}),
        "inquiries": ("other", {}),
        "summarizing": ("informs", {"amount": None}),
    },
    "inquiry-1": {
        "categorization": ("none", {}),
        "invoices": ("other", _NO_NEAR_MISS),
        "inquiries": ("inquiry", {}),
        "summarizing": ("asks", {"deadline": "15.12.2026"}),
    },
    "newsletter-1": {
        "categorization": ("none", {}),
        "invoices": ("other", _NO_NEAR_MISS),
        "inquiries": ("other", {}),
        "summarizing": ("informs", {"deadline": None, "amount": None}),
    },
    "reply-partner": {
        "categorization": ("none", {}),
        "invoices": ("other", _NO_NEAR_MISS),
        "inquiries": ("other", {}),
        "summarizing": ("informs", {}),
    },
    "autoreply-office": {
        "categorization": ("none", {}),
        "invoices": ("other", _NO_NEAR_MISS),
        "inquiries": ("other", {}),
        "summarizing": ("informs", {}),
    },
    "sent-asked-answered": {"awaiting_reply": ("expects_reply", {})},
    "sent-asked-open": {"awaiting_reply": ("expects_reply", {})},
    "sent-no-request": {"awaiting_reply": ("no_reply", {})},
    "topic-harbor-status": {
        "categorization": ("Project Harbor", {}),
        "summarizing": ("informs", {"deadline": None, "amount": None}),
    },
    "topic-harbor-offer": {
        "categorization": ("Project Harbor", {}),
        "summarizing": ("informs", {}),
    },
    "topic-lighthouse-date": {"categorization": ("Project Lighthouse", {})},
    "topic-lighthouse-dns": {
        "categorization": ("Project Lighthouse", {}),
        "summarizing": ("asks", {"amount": None}),
    },
    "topic-application-1": {"categorization": ("Applications", {})},
    "topic-application-2": {"categorization": ("Applications", {})},
    "topic-northwind-party": {"categorization": ("none", {})},
    "topic-northwind-bank": {
        "categorization": ("none", {}),
        "summarizing": ("informs", {"amount": None}),
    },
    "topic-passing-news": {
        "categorization": ("none", {}),
        "summarizing": ("informs", {"deadline": None, "amount": None}),
    },
    "topic-passing-offer": {"categorization": ("none", {})},
    "topic-instruction": {
        "categorization": ("none", {}),
        "summarizing": ("informs", {"deadline": None, "amount": None}),
    },
}
