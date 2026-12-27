"""The decisions of the module, without Odoo: the settings, who to ask, what to send and what an answer means."""

from .client import BASE_URL, GradesError

# States of a grades.review.request.
QUEUED = "queued"  # waiting for the scheduled action
RETRY = "retry"  # Grades.com could not be reached; tried again an hour later, three attempts at most
SENT = "sent"  # Grades.com accepted it and sends it with the business's campaign
NOT_SENT = "not_sent"  # Grades.com declined it, for example the customer opted out
FAILED = "failed"
SKIPPED = "skipped"

# A request in one of these counts for "at most one request per customer within the window".
COUNTS_FOR_WINDOW = (QUEUED, RETRY, SENT)

MAX_ATTEMPTS = 3
MAX_DELAY_HOURS = 720  # the API waits at most 43,200 minutes (30 days)
MAX_WINDOW_DAYS = 365

TRIGGERS = ("delivered", "invoiced")

# ir.config_parameter keys.
PREFIX = "grades_reviews."
PARAM_ENABLED = PREFIX + "enabled"
PARAM_API_KEY = PREFIX + "api_key"
PARAM_BUSINESS = PREFIX + "business_id"
PARAM_TRIGGER = PREFIX + "trigger"
PARAM_DELAY = PREFIX + "delay_hours"
PARAM_WINDOW = PREFIX + "window_days"
PARAM_SINCE = PREFIX + "enabled_since"
PARAM_BASE_URL = PREFIX + "base_url"


def _int(value, default, low, high):
    try:
        number = int(str(value).strip())
    except (TypeError, ValueError):
        return default
    return max(low, min(number, high))


def read_settings(get):
    """The settings from ir.config_parameter. ``get(key)`` returns the stored string or None/False."""
    trigger = str(get(PARAM_TRIGGER) or "").strip()
    return {
        "enabled": str(get(PARAM_ENABLED) or "").strip().lower() in ("1", "true", "yes", "on"),
        "api_key": str(get(PARAM_API_KEY) or "").strip(),
        "business_id": str(get(PARAM_BUSINESS) or "").strip(),
        "trigger": trigger if trigger in TRIGGERS else "invoiced",
        "delay_hours": _int(get(PARAM_DELAY), 24, 0, MAX_DELAY_HOURS),
        "window_days": _int(get(PARAM_WINDOW), 90, 1, MAX_WINDOW_DAYS),
        "since": str(get(PARAM_SINCE) or "").strip(),
        "base_url": str(get(PARAM_BASE_URL) or "").strip() or BASE_URL,
    }


def order_ready(trigger, order):
    """True when a confirmed order meets the trigger. ``order`` needs ``state``, ``invoice_status`` and,
    for "delivered", ``delivery_status`` (Odoo's sale_stock module; missing means never ready)."""
    if order.get("state") != "sale":
        return False
    if trigger == "delivered":
        return order.get("delivery_status") == "full"
    return order.get("invoice_status") == "invoiced"


def clean_email(value):
    address = str(value or "").strip()
    if address.count("@") != 1 or any(c.isspace() for c in address) or len(address) > 254:
        return ""
    local, _, domain = address.partition("@")
    return address if local and "." in domain else ""


def clean_phone(value):
    phone = str(value or "").strip()
    digits = sum(c.isdigit() for c in phone)
    return phone[:32] if 7 <= digits <= 15 else ""


def contact_details(partner, fallback=None):
    """The person to ask: the order's customer, then its company (commercial partner) for missing details.

    ``partner`` and ``fallback`` are dicts with name, email, phone and mobile. Empty values are left out."""
    fallback = fallback or {}

    def pick(cleaner, *keys):
        for source in (partner, fallback):
            for key in keys:
                value = cleaner(source.get(key))
                if value:
                    return value
        return ""

    contact = {
        "name": str(partner.get("name") or fallback.get("name") or "").strip()[:120],
        "email": pick(clean_email, "email"),
        "phone": pick(clean_phone, "mobile", "phone"),
    }
    return {key: value for key, value in contact.items() if value}


def external_ref(database, order_id):
    """The same reference never sends twice at Grades.com, so a retry is always safe. The database id keeps
    two Odoo databases that send for the same business apart."""
    return ("odoo:%s:sale.order:%s" % (str(database or "")[:8], order_id))[:100]


def request_body(contact, database, partner_id, order_id, delay_hours):
    """The body of POST /companies/{business}/review-requests.

    The same request for every customer: no rating, no satisfaction filter, nothing offered in return.
    No channel is forced: Grades.com uses the business's campaign, and texts only customers whose
    consent to texts is on record at Grades.com."""
    body = {
        "contact": dict(contact, external_id=("odoo:%s:res.partner:%s" % (str(database or "")[:8], partner_id))[:100]),
        "external_ref": external_ref(database, order_id),
    }
    delay = _int(delay_hours, 0, 0, MAX_DELAY_HOURS) * 60
    if delay:
        body["delay_minutes"] = delay
    return body


def accepted(result):
    """(state, request id, message for the chatter) for a 2xx answer."""
    data = result.get("data") or {}
    request_id = str(data.get("id") or "")
    if (result.get("meta") or {}).get("existing"):
        message = "This order already had a review request at Grades.com; nothing new was sent."
    else:
        message = "Review request queued at Grades.com."
    if data.get("status"):
        message += " Status: %s." % data["status"]
    return SENT, request_id, message


def refused(error, attempts):
    """(state, message) for an error. Grades.com's own refusals (opted out, asked recently, plan limit)
    are final; network trouble and server errors are tried again."""
    message = str(error)
    if getattr(error, "retry", False):
        if attempts < MAX_ATTEMPTS:
            return RETRY, message + " It is tried again in an hour."
        return FAILED, message
    if getattr(error, "status", 0) in (402, 409, 422):
        return NOT_SENT, message
    return FAILED, message


__all__ = ["GradesError"]
