"""Odoo tests (run with: odoo-bin -d test_db -i grades_reviews --test-enable --test-tags /grades_reviews --stop-after-init).
They never call Grades.com: the client is replaced by a fake."""

from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.fields import Command
from odoo.tests import tagged
from odoo.addons.sale.tests.common import TestSaleCommon

from ..lib import logic
from ..lib.client import GradesError

BUSINESS = "4b2551e3-0000-4000-8000-000000000001"


class FakeClient:
    def __init__(self, error=None):
        self.calls = []
        self.error = error

    def send_review_request(self, company, body, idempotency_key=None):
        self.calls.append((company, body))
        if self.error:
            raise self.error
        return {"data": {"id": "req-%s" % len(self.calls), "status": "scheduled"}, "meta": {"existing": False}}


@tagged("post_install", "-at_install")
class TestReviewRequests(TestSaleCommon):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        params = cls.env["ir.config_parameter"].sudo()
        params.set_param(logic.PARAM_ENABLED, "True")
        params.set_param(logic.PARAM_API_KEY, "gk_live_for_the_tests")
        params.set_param(logic.PARAM_BUSINESS, BUSINESS)
        params.set_param(logic.PARAM_TRIGGER, "invoiced")
        params.set_param(logic.PARAM_SINCE, fields.Datetime.to_string(fields.Datetime.now() - timedelta(days=1)))
        cls.partner = cls.partner_a
        cls.partner.write({"email": "lena@example.com"})
        cls.Request = cls.env["grades.review.request"]

    def _invoiced_order(self, partner=None):
        order = self.env["sale.order"].create({
            "partner_id": (partner or self.partner).id,
            "order_line": [Command.create({"product_id": self.company_data["product_order_no"].id, "product_uom_qty": 1})],
        })
        order.action_confirm()
        order._create_invoices().action_post()
        self.assertEqual(order.invoice_status, "invoiced")
        return order

    def _run(self, client):
        with patch.object(type(self.Request), "_grades_client", lambda self, settings: client):
            self.Request._cron_process()

    def test_one_request_per_invoiced_order_with_a_chatter_note(self):
        order = self._invoiced_order()
        client = FakeClient()
        self._run(client)
        self._run(client)
        self.assertEqual(len(client.calls), 1)
        company, body = client.calls[0]
        self.assertEqual(company, BUSINESS)
        self.assertEqual(body["contact"]["email"], "lena@example.com")
        self.assertTrue(body["external_ref"].endswith(":sale.order:%s" % order.id))
        self.assertEqual(body["delay_minutes"], 1440)
        row = order.grades_review_request_ids
        self.assertEqual((row.state, row.request_id), (logic.SENT, "req-1"))
        self.assertIn("Grades.com: Review request queued", order.message_ids[0].body)

    def test_nothing_when_sending_is_off(self):
        self.env["ir.config_parameter"].sudo().set_param(logic.PARAM_ENABLED, "False")
        order = self._invoiced_order()
        client = FakeClient()
        self._run(client)
        self.assertFalse(client.calls)
        self.assertFalse(order.grades_review_request_ids)

    def test_orders_from_before_sending_was_turned_on_are_never_asked(self):
        order = self._invoiced_order()
        order.date_order = fields.Datetime.now() - timedelta(days=30)
        client = FakeClient()
        self._run(client)
        self.assertFalse(order.grades_review_request_ids)

    def test_customer_without_email_or_phone_is_skipped(self):
        partner = self.env["res.partner"].create({"name": "No Contact"})
        order = self._invoiced_order(partner)
        client = FakeClient()
        self._run(client)
        self.assertFalse(client.calls)
        self.assertEqual(order.grades_review_request_ids.state, logic.SKIPPED)
        self.assertIn("no email address or phone number", order.message_ids[0].body)

    def test_one_request_per_customer_within_the_window(self):
        first = self._invoiced_order()
        client = FakeClient()
        self._run(client)
        second = self._invoiced_order()
        self._run(client)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(first.grades_review_request_ids.state, logic.SENT)
        self.assertEqual(second.grades_review_request_ids.state, logic.SKIPPED)

    def test_grades_refusal_is_final_and_does_not_count_for_the_window(self):
        order = self._invoiced_order()
        self._run(FakeClient(GradesError("The customer opted out. (Grades.com, error 409)", 409)))
        self.assertEqual(order.grades_review_request_ids.state, logic.NOT_SENT)
        self.assertIn("opted out", order.message_ids[0].body)

    def test_network_trouble_is_retried_later(self):
        order = self._invoiced_order()
        self._run(FakeClient(GradesError("Could not reach Grades.com.", 0, True)))
        row = order.grades_review_request_ids
        self.assertEqual((row.state, row.attempts), (logic.RETRY, 1))
        self.assertGreater(row.next_attempt, fields.Datetime.now())

    def test_api_key_parameter_is_admin_only(self):
        sales_manager = self.env["res.users"].create({
            "name": "Sales Manager",
            "login": "grades_sales_manager",
            "groups_id": [Command.set([self.env.ref("sales_team.group_sale_manager").id])],
        })
        params = self.env["ir.config_parameter"].with_user(sales_manager)
        if hasattr(params, "has_access"):  # Odoo 18
            self.assertFalse(params.has_access("read"))
        else:  # Odoo 17
            self.assertFalse(params.check_access_rights("read", raise_exception=False))
