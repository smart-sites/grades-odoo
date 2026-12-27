"""The queue of review requests. A scheduled action (every 15 minutes) finds the orders that became fully
delivered or fully invoiced, queues one request per order and sends the queued requests to Grades.com."""

import logging
from datetime import timedelta

from odoo import _, api, fields, models

from ..lib import logic
from ..lib.client import GradesClient, GradesError

_logger = logging.getLogger(__name__)

STATES = [
    (logic.QUEUED, "Queued"),
    (logic.RETRY, "Retry"),
    (logic.SENT, "Sent"),
    (logic.NOT_SENT, "Not sent"),
    (logic.FAILED, "Failed"),
    (logic.SKIPPED, "Skipped"),
]
BATCH = 100


class GradesReviewRequest(models.Model):
    _name = "grades.review.request"
    _description = "Grades.com review request"
    _order = "id desc"
    _rec_name = "order_id"

    order_id = fields.Many2one("sale.order", required=True, index=True, ondelete="cascade", readonly=True)
    partner_id = fields.Many2one(
        "res.partner", string="Customer", required=True, index=True, ondelete="cascade", readonly=True,
        help="The customer's company (commercial partner): the window counts per company.",
    )
    company_id = fields.Many2one(related="order_id.company_id", store=True, readonly=True)
    state = fields.Selection(STATES, required=True, default=logic.QUEUED, index=True, readonly=True)
    attempts = fields.Integer(readonly=True)
    next_attempt = fields.Datetime(default=fields.Datetime.now, readonly=True)
    request_id = fields.Char("Grades.com request ID", readonly=True)
    message = fields.Char(readonly=True)

    _sql_constraints = [
        ("order_unique", "unique(order_id)", "An order has at most one Grades.com review request."),
    ]

    # Settings

    @api.model
    def _grades_settings(self):
        params = self.env["ir.config_parameter"].sudo()
        return logic.read_settings(params.get_param)

    @api.model
    def _grades_client(self, settings):
        return GradesClient(settings["api_key"], settings["base_url"])

    # Scheduled action

    @api.model
    def _cron_process(self):
        settings = self._grades_settings()
        if not settings["enabled"]:
            return
        if not settings["since"]:
            # Turned on without the Settings page (for example by a system parameter): start from now, so
            # orders from before are never asked.
            self.env["ir.config_parameter"].sudo().set_param(
                logic.PARAM_SINCE, fields.Datetime.to_string(fields.Datetime.now())
            )
            return
        self._enqueue_ready_orders(settings)
        self._send_queued(settings)

    @api.model
    def _ready_domain(self, settings):
        """Confirmed orders that meet the trigger, have no request yet and were confirmed after sending was
        turned on (orders from before are never asked)."""
        domain = [("state", "=", "sale"), ("grades_review_request_ids", "=", False)]
        if settings["since"]:
            domain.append(("date_order", ">=", settings["since"]))
        if settings["trigger"] == "delivered":
            if "delivery_status" not in self.env["sale.order"]._fields:
                return None  # needs the Inventory app (sale_stock)
            domain.append(("delivery_status", "=", "full"))
        else:
            domain.append(("invoice_status", "=", "invoiced"))
        return domain

    @api.model
    def _enqueue_ready_orders(self, settings):
        domain = self._ready_domain(settings)
        if domain is None:
            _logger.warning("Grades.com: the trigger is 'fully delivered' but the Inventory app is not installed.")
            return self.browse()
        created = self.browse()
        for order in self.env["sale.order"].sudo().search(domain, order="id", limit=BATCH):
            values = {
                "state": order.state,
                "invoice_status": order.invoice_status,
                "delivery_status": order["delivery_status"] if "delivery_status" in order._fields else None,
            }
            if logic.order_ready(settings["trigger"], values):
                created |= self._enqueue(order, settings)
        return created

    @api.model
    def _contact(self, order):
        def values(partner):
            data = {"name": partner.name, "email": partner.email, "phone": partner.phone}
            if "mobile" in partner._fields:
                data["mobile"] = partner.mobile
            return data

        partner = order.partner_id
        return logic.contact_details(values(partner), values(partner.commercial_partner_id))

    @api.model
    def _enqueue(self, order, settings):
        """One row per order: queued, or skipped with the reason (so the order is not looked at again)."""
        customer = order.partner_id.commercial_partner_id
        contact = self._contact(order)
        state, message = logic.QUEUED, ""
        if not contact.get("email") and not contact.get("phone"):
            state = logic.SKIPPED
            message = _("no review request, the customer has no email address or phone number.")
        else:
            since = fields.Datetime.now() - timedelta(days=settings["window_days"])
            recent = self.sudo().search_count(
                [
                    ("partner_id", "=", customer.id),
                    ("state", "in", list(logic.COUNTS_FOR_WINDOW)),
                    ("create_date", ">", since),
                ],
                limit=1,
            )
            if recent:
                state = logic.SKIPPED
                message = _("no review request, this customer was already asked in the last %s days.", settings["window_days"])
        row = self.sudo().create({"order_id": order.id, "partner_id": customer.id, "state": state, "message": message})
        if state == logic.SKIPPED:
            row._note(message)
        return row

    @api.model
    def _send_queued(self, settings):
        rows = self.sudo().search(
            [("state", "in", [logic.QUEUED, logic.RETRY]), ("next_attempt", "<=", fields.Datetime.now())],
            order="id",
            limit=BATCH,
        )
        client = self._grades_client(settings)
        for row in rows:
            row._send(settings, client)
            if not self.env.registry.in_test_mode():
                self.env.cr.commit()  # keep what was sent if a later row fails

    def _send(self, settings, client):
        self.ensure_one()
        order = self.order_id
        if order.state != "sale":
            return self._finish(logic.SKIPPED, _("no review request, the order is no longer confirmed."))
        contact = self._contact(order)
        if not contact.get("email") and not contact.get("phone"):
            return self._finish(logic.SKIPPED, _("no review request, the customer has no email address or phone number."))

        database = self.env["ir.config_parameter"].sudo().get_param("database.uuid") or ""
        body = logic.request_body(contact, database, self.partner_id.id, order.id, settings["delay_hours"])
        try:
            result = client.send_review_request(settings["business_id"], body)
        except GradesError as error:
            state, message = logic.refused(error, self.attempts + 1)
            return self._finish(state, message)
        state, request_id, message = logic.accepted(result)
        return self._finish(state, message, request_id)

    def _finish(self, state, message, request_id=None):
        values = {"state": state, "message": (message or "")[:1000], "attempts": self.attempts + 1}
        if request_id:
            values["request_id"] = request_id
        if state == logic.RETRY:
            values["next_attempt"] = fields.Datetime.now() + timedelta(hours=1)
        self.write(values)
        if state != logic.RETRY:
            self._note(message)
        return state

    def _note(self, message):
        """A note in the order's chatter. Never holds review text, only what happened to the request."""
        for row in self:
            row.order_id.sudo().message_post(
                body=_("Grades.com: %s", message), message_type="comment", subtype_xmlid="mail.mt_note"
            )

    @api.model
    def _skip_waiting(self):
        """When sending is turned off, requests that have not gone out yet are not sent later."""
        self.sudo().search([("state", "in", [logic.QUEUED, logic.RETRY])]).write(
            {"state": logic.SKIPPED, "message": _("no review request, sending was turned off before it went out.")}
        )
