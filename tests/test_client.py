import unittest
from unittest.mock import patch

import requests
from stand_in import BUSINESS, KEY, StandIn

from grades_lib.client import GradesClient, GradesError

BODY = {"contact": {"email": "lena@example.com"}, "external_ref": "odoo:abcd1234:sale.order:7"}


class ClientTest(unittest.TestCase):
    def setUp(self):
        self.api = StandIn()
        self.addCleanup(self.api.stop)
        self.client = GradesClient(KEY, self.api.address)

    def test_sends_one_review_request_with_the_key_and_an_idempotency_key(self):
        result = self.client.send_review_request(BUSINESS, BODY)
        self.assertEqual(result["data"]["status"], "scheduled")
        method, path, headers, sent = self.api.calls[-1]
        self.assertEqual((method, path), ("POST", "/api/v1/companies/%s/review-requests" % BUSINESS))
        self.assertEqual(headers["Authorization"], "Bearer " + KEY)
        self.assertTrue(headers["Idempotency-Key"])
        self.assertTrue(headers["User-Agent"].startswith("grades-odoo/"))
        self.assertEqual(sent, BODY)

    def test_the_same_reference_answers_the_existing_request(self):
        first = self.client.send_review_request(BUSINESS, BODY)
        again = self.client.send_review_request(BUSINESS, BODY)
        self.assertEqual(first["data"]["id"], again["data"]["id"])
        self.assertTrue(again["meta"]["existing"])

    def test_lists_the_businesses_for_the_test_connection_button(self):
        self.assertEqual(self.client.list_businesses()[0]["uuid"], BUSINESS)
        self.assertEqual(self.api.calls[-1][:2], ("GET", "/api/v1/companies"))

    def test_a_wrong_key_is_a_401_that_never_shows_the_key(self):
        with self.assertRaises(GradesError) as caught:
            GradesClient("gk_live_wrong", self.api.address).list_businesses()
        self.assertEqual(caught.exception.status, 401)
        self.assertFalse(caught.exception.retry)
        self.assertNotIn("gk_live_wrong", str(caught.exception))
        self.assertNotIn(KEY, repr(self.client))

    def test_an_empty_key_and_a_bad_business_id_are_refused_before_any_call(self):
        with self.assertRaises(GradesError):
            GradesClient("  ", self.api.address).list_businesses()
        with self.assertRaises(GradesError):
            self.client.send_review_request("../companies", BODY)
        self.assertEqual(self.api.calls, [])

    def test_a_refusal_shows_the_detail_and_is_final(self):
        self.api.answers.append((409, {"type": "about:blank", "title": "Conflict", "status": 409, "detail": "The customer opted out."}))
        with self.assertRaises(GradesError) as caught:
            self.client.send_review_request(BUSINESS, BODY)
        self.assertEqual(caught.exception.status, 409)
        self.assertFalse(caught.exception.retry)
        self.assertIn("The customer opted out.", str(caught.exception))

    def test_rate_limit_and_server_errors_are_tried_again(self):
        self.api.answers.append((429, {"title": "Too Many Requests", "status": 429}, {"Retry-After": "30"}))
        with self.assertRaises(GradesError) as caught:
            self.client.send_review_request(BUSINESS, BODY)
        self.assertTrue(caught.exception.retry)
        self.assertIn("30 seconds", str(caught.exception))
        self.api.answers.append((502, b"<html>bad gateway</html>"))
        with self.assertRaises(GradesError) as caught:
            self.client.send_review_request(BUSINESS, BODY)
        self.assertEqual((caught.exception.status, caught.exception.retry), (502, True))

    def test_network_trouble_is_tried_again(self):
        with patch.object(requests, "request", side_effect=requests.ConnectionError("down")):
            with self.assertRaises(GradesError) as caught:
                GradesClient(KEY, self.api.address).list_businesses()
        self.assertEqual((caught.exception.status, caught.exception.retry), (0, True))
        with patch.object(requests, "request", side_effect=requests.Timeout()):
            with self.assertRaises(GradesError) as caught:
                GradesClient(KEY, self.api.address).list_businesses()
        self.assertIn("too long", str(caught.exception))
