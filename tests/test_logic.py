import unittest

from grades_lib import logic
from grades_lib.client import GradesError


def params(**values):
    return lambda key: values.get(key.replace("grades_reviews.", ""))


class SettingsTest(unittest.TestCase):
    def test_defaults_are_off_invoiced_24_hours_90_days(self):
        settings = logic.read_settings(params())
        self.assertEqual(
            {k: settings[k] for k in ("enabled", "trigger", "delay_hours", "window_days", "base_url")},
            {"enabled": False, "trigger": "invoiced", "delay_hours": 24, "window_days": 90,
             "base_url": "https://app.grades.com/api/v1"},
        )

    def test_values_from_ir_config_parameter(self):
        settings = logic.read_settings(params(enabled="True", trigger="delivered", delay_hours="0", window_days="30",
                                              api_key=" gk_live_x ", business_id="b"))
        self.assertTrue(settings["enabled"])
        self.assertEqual((settings["trigger"], settings["delay_hours"], settings["window_days"]), ("delivered", 0, 30))
        self.assertEqual(settings["api_key"], "gk_live_x")

    def test_out_of_range_values_are_kept_inside_what_grades_accepts(self):
        settings = logic.read_settings(params(enabled="False", trigger="paid", delay_hours="9999", window_days="0"))
        self.assertFalse(settings["enabled"])
        self.assertEqual((settings["trigger"], settings["delay_hours"], settings["window_days"]), ("invoiced", 720, 1))
        self.assertEqual(logic.read_settings(params(delay_hours="x"))["delay_hours"], 24)


class TriggerTest(unittest.TestCase):
    def test_invoiced(self):
        self.assertTrue(logic.order_ready("invoiced", {"state": "sale", "invoice_status": "invoiced"}))
        self.assertFalse(logic.order_ready("invoiced", {"state": "sale", "invoice_status": "to invoice"}))
        self.assertFalse(logic.order_ready("invoiced", {"state": "cancel", "invoice_status": "invoiced"}))

    def test_delivered(self):
        self.assertTrue(logic.order_ready("delivered", {"state": "sale", "delivery_status": "full"}))
        self.assertFalse(logic.order_ready("delivered", {"state": "sale", "delivery_status": "partial"}))
        # Without the Inventory app there is no delivery status: never ready.
        self.assertFalse(logic.order_ready("delivered", {"state": "sale", "invoice_status": "invoiced"}))


class ContactTest(unittest.TestCase):
    def test_customer_first_then_company(self):
        contact = logic.contact_details(
            {"name": "Lena Alvarez", "email": "", "phone": "", "mobile": False},
            {"name": "Alvarez Co", "email": "office@alvarez.example", "phone": "+1 212 555 0100"},
        )
        self.assertEqual(contact, {"name": "Lena Alvarez", "email": "office@alvarez.example", "phone": "+1 212 555 0100"})

    def test_mobile_before_phone_and_bad_values_left_out(self):
        contact = logic.contact_details({"name": "Lena", "email": "lena at example", "phone": "+1 212 555 0100",
                                         "mobile": "+1 917 555 0199"})
        self.assertEqual(contact, {"name": "Lena", "phone": "+1 917 555 0199"})
        self.assertEqual(logic.contact_details({"name": "", "email": False, "phone": "12"}), {})

    def test_email_and_phone_cleaning(self):
        self.assertEqual(logic.clean_email(" a@b.co "), "a@b.co")
        for bad in ("a@b", "a@@b.co", "a b@c.co", "@b.co", None, False):
            self.assertEqual(logic.clean_email(bad), "")
        self.assertEqual(logic.clean_phone("(212) 555-0100"), "(212) 555-0100")
        self.assertEqual(logic.clean_phone("123"), "")


class BodyTest(unittest.TestCase):
    def test_same_body_for_every_customer_with_no_rating_or_channel(self):
        body = logic.request_body({"name": "Lena", "email": "lena@example.com"}, "abcd1234-ffff", 42, 7, 24)
        self.assertEqual(body, {
            "contact": {"name": "Lena", "email": "lena@example.com", "external_id": "odoo:abcd1234:res.partner:42"},
            "external_ref": "odoo:abcd1234:sale.order:7",
            "delay_minutes": 1440,
        })

    def test_no_delay_field_when_zero_and_the_delay_is_capped(self):
        self.assertNotIn("delay_minutes", logic.request_body({"email": "a@b.co"}, "db", 1, 1, 0))
        self.assertEqual(logic.request_body({"email": "a@b.co"}, "db", 1, 1, 5000)["delay_minutes"], 43200)


class AnswerTest(unittest.TestCase):
    def test_accepted(self):
        state, request_id, message = logic.accepted({"data": {"id": "r1", "status": "scheduled"}, "meta": {"existing": False}})
        self.assertEqual((state, request_id), (logic.SENT, "r1"))
        self.assertIn("queued", message)
        self.assertIn("scheduled", message)
        _, _, again = logic.accepted({"data": {"id": "r1"}, "meta": {"existing": True}})
        self.assertIn("nothing new was sent", again)

    def test_grades_refusals_are_final(self):
        for status in (402, 409, 422):
            self.assertEqual(logic.refused(GradesError("no", status), 1)[0], logic.NOT_SENT)
        self.assertEqual(logic.refused(GradesError("bad key", 401), 1)[0], logic.FAILED)

    def test_network_trouble_is_tried_three_times(self):
        error = GradesError("Could not reach Grades.com.", 0, True)
        self.assertEqual(logic.refused(error, 1)[0], logic.RETRY)
        self.assertEqual(logic.refused(error, 2)[0], logic.RETRY)
        self.assertEqual(logic.refused(error, 3)[0], logic.FAILED)
