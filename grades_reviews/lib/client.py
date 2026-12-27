"""A small client for the Grades.com Reviews API (https://app.grades.com/openapi.json).

It does not import Odoo, so it can be tested anywhere."""

import uuid

import requests

VERSION = "1.0.0"
BASE_URL = "https://app.grades.com/api/v1"
TIMEOUT = 30
USER_AGENT = "grades-odoo/" + VERSION
KEY_MESSAGE = "Add a valid Grades.com API key. Create one at https://my.grades.com/connect."


class GradesError(Exception):
    """A message that is safe to show to the user. Never contains the API key.

    ``status`` is the HTTP status (0 when Grades.com could not be reached) and ``retry`` is True when
    the same call may work later (network trouble, rate limit, server error)."""

    def __init__(self, message, status=0, retry=False):
        super().__init__(message)
        self.status = status
        self.retry = retry


def business_id(value):
    """The Business ID goes into the URL path, so only a real UUID is accepted."""
    try:
        return str(uuid.UUID(str(value or "").strip()))
    except ValueError:
        raise GradesError(
            "The Business ID must be an ID such as 4b2551e3-0000-4000-8000-000000000000."
        ) from None


class GradesClient:
    def __init__(self, api_key, base_url=BASE_URL, session=None):
        self._api_key = (api_key or "").strip()
        self._base_url = (base_url or BASE_URL).rstrip("/")
        self._session = session or requests

    def __repr__(self):
        return "GradesClient()"

    def _call(self, method, path, body=None, idempotency_key=None):
        key = self._api_key
        if not key or not key.isascii() or any(c.isspace() for c in key):
            raise GradesError(KEY_MESSAGE, 401)
        headers = {
            "Authorization": "Bearer " + key,
            "Accept": "application/json",
            "User-Agent": USER_AGENT,
        }
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        try:
            response = self._session.request(
                method,
                self._base_url + path,
                json=body,
                headers=headers,
                timeout=TIMEOUT,
                allow_redirects=False,
            )
        except requests.Timeout:
            raise GradesError("Grades.com took too long to answer.", 0, True) from None
        except requests.RequestException:
            raise GradesError("Could not reach Grades.com.", 0, True) from None

        try:
            data = response.json()
        except ValueError:
            data = None
        status = response.status_code
        if 200 <= status < 300:
            if not isinstance(data, dict):
                raise GradesError("Grades.com sent an answer this module could not read.", status, True)
            return data

        detail = ""
        if isinstance(data, dict):
            detail = str(data.get("detail") or data.get("title") or "")[:500]
        if status == 401:
            detail = detail or KEY_MESSAGE
        if status == 429:
            detail = detail or "Too many requests."
            wait = str(response.headers.get("Retry-After", ""))
            if wait.isdigit():
                detail += " Try again in %s seconds." % wait
        raise GradesError(
            "%s (Grades.com, error %s)" % (detail or "The request did not work.", status),
            status,
            status == 429 or status >= 500,
        )

    def list_businesses(self):
        """The businesses (locations) the key can reach. Read-only."""
        return self._call("GET", "/companies").get("data") or []

    def send_review_request(self, company, body, idempotency_key=None):
        """Queues one review request: Grades.com emails (or texts) a real customer.

        Only called after an administrator turned sending on. The same ``external_ref`` never sends twice."""
        return self._call(
            "POST",
            "/companies/%s/review-requests" % business_id(company),
            body,
            idempotency_key or str(uuid.uuid4()),
        )
