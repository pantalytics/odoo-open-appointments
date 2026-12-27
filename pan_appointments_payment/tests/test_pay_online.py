# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from datetime import timedelta

from odoo.addons.pan_appointments.tests.online import OnlineCase
from odoo.fields import Command
from odoo.tests import JsonRpcException, tagged
from odoo.tools import mute_logger

from .common import PayMixin


@tagged("post_install", "-at_install")
class TestPayOnline(PayMixin, OnlineCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_payment()
        cls.paid = cls._pay_type(name="Paid advice")

    def _pay(self, booking, **params):
        return self.make_jsonrpc_request(
            f"/appointments/booking/{booking.token}/transaction",
            {
                "provider_id": self.provider.id,
                "payment_method_id": self.method.id,
                "token_id": None,
                "flow": "direct",
                "tokenization_requested": False,
                "landing_route": "/evil",
                "amount": 0.01,
                "is_validation": False,
                "access_token": "",
                "csrf_token": "x",
                **params,
            },
        )

    def _page(self, booking, path="/pay"):
        return self.url_open(f"/appointments/booking/{booking.token}{path}")

    def test_price_before_starting(self):
        for url in (
            "",
            f"/{self.paid.id}",
            f"/{self.paid.id}/details?start={self.text}",
        ):
            page = self.url_open(f"/appointments{url}").text
            self.assertIn("60.50", page, url)
        self.assertIn("Continue to Payment", page)
        self.assertNotIn(">Book<", page)
        page = self.url_open(f"/appointments/{self.kind.id}/details?start={self.text}")
        self.assertNotIn("o_pan_price", page.text)
        self.assertNotIn("Continue to Payment", page.text)

    def test_price_for_more_people(self):
        self.paid.write(
            {"manage_capacity": True, "user_capacity": 5, "price_per": "place"}
        )
        page = self.url_open(
            f"/appointments/{self.paid.id}/details?start={self.text}&places=3"
        ).text
        self.assertIn("per person", page)
        self.assertIn("181.50", page)
        self._book(self.paid, places=3)
        self.assertEqual(self._bookings(self.paid).amount_total, 181.5)

    def test_an_old_page_with_another_price(self):
        self.paid.write(
            {"manage_capacity": True, "user_capacity": 5, "price_per": "place"}
        )
        self._book(self.paid)
        booking = self._bookings(self.paid)
        page = self._page(booking).text
        route = re.search(r'data-transaction-route="([^"]*)"', page).group(1)
        params = {
            "provider_id": self.provider.id,
            "payment_method_id": self.method.id,
            "flow": "direct",
        }
        booking.places = 2
        with (
            mute_logger("odoo.http"),
            self.assertRaisesRegex(JsonRpcException, "ValidationError"),
        ):
            self.make_jsonrpc_request(route, params)
        self.assertFalse(booking.transaction_ids)
        page = self._page(booking).text
        self.assertIn("121.00", page)
        route = re.search(r'data-transaction-route="([^"]*)"', page).group(1)
        self.make_jsonrpc_request(route, params)
        self.assertEqual(booking.transaction_ids.amount, 121)

    def test_book_and_pay(self):
        page = self._book(self.paid)
        booking = self._bookings(self.paid)
        self.assertTrue(page.url.endswith(f"/{booking.token}/pay"))
        self.assertIn("o_payment_form", page.text)
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertNotIn(">Booked<", page.text)
        values = self._pay(booking)
        transaction = booking.transaction_ids
        self.assertEqual(values["reference"], transaction.reference)
        self.assertEqual(transaction.amount, 60.5)
        self.assertEqual(
            transaction.landing_route, f"/appointments/booking/{booking.token}?new=1"
        )
        # The webhook first, then the customer comes back
        transaction._set_done()
        page = self._page(booking)
        self.assertIn("We have your payment", page.text)
        self.assertNotIn("Choose Another Time", page.text)
        result = self.make_jsonrpc_request("/payment/status/poll", {"csrf_token": "x"})
        self.assertEqual(result["state"], "done")
        page = self.url_open(result["landing_route"])
        self.assertIn("</i>Booked", page.text)
        self.assertIn("60.50", page.text)
        # Not the invoice: anybody can type this address
        self.assertNotIn("/my/invoices", page.text)
        self.assertTrue(self._page(booking).url.endswith(f"{booking.token}"))

    def test_paying_from_a_frame_on_another_website(self):
        link = self.env["pan.appointment.invite"].create(
            {
                "type_ids": self.paid.ids,
                "short_code": "paid",
                "embed_sites": "shop.example.com",
            }
        )
        data = {
            "name": "Carla",
            "email": "carla@example.com",
            "start": self.text,
            "key": "0123456789",
            "invite": link.token,
        }
        url = f"/appointments/{self.paid.id}"
        framed = self.url_open(f"{url}/book/embed", data=data)
        booking = self._bookings(self.paid)
        self.assertIn("shop.example.com", framed.headers["Content-Security-Policy"])
        self.assertIn("60.50", framed.text)
        self.assertRegex(framed.text, rf'target="_blank"[^>]*{booking.token}/pay"')
        self.assertNotIn("o_payment_form", framed.text)
        self.assertNotIn("/release", framed.text)
        # The page to pay on is in nobody's frame
        page = self._page(booking)
        self.assertIn("o_payment_form", page.text)
        self.assertEqual(
            page.headers["Content-Security-Policy"], "frame-ancestors 'self'"
        )
        booking.pay_until = "2020-01-01"
        self._book(self.kind, email="other@example.com")
        again = self.url_open(framed.url).text
        self.assertIn("no longer free", again)
        self.assertRegex(again, rf'href="{url}\?[^"]*embed=1[^"]*">Choose Another Time')
        booking.pay_until = "2100-01-01"
        self._pay(booking)
        booking.transaction_ids._set_done()
        self.assertIn("We have your payment", self.url_open(framed.url).text)

    def test_getting_the_page_changes_nothing(self):
        self._book(self.paid)
        booking = self._bookings(self.paid)
        until = booking.pay_until
        for path in ("", "/pay", "/pay?other=1"):
            self._page(booking, path)
        self.assertEqual((booking.pay_until, booking.state), (until, "unpaid"))
        self.assertFalse(booking.transaction_ids)

    def test_failed_and_pending(self):
        self._book(self.paid)
        booking = self._bookings(self.paid)
        self._pay(booking)
        booking.transaction_ids._set_error("Card refused")
        page = self._page(booking).text
        self.assertIn("The payment did not work", page)
        self.assertIn("o_payment_form", page)
        self.provider.pending_msg = "<p>Bank account 123</p>"
        self._pay(booking)
        booking.transaction_ids.sorted("id")[-1:]._set_pending()
        page = self._page(booking).text
        self.assertIn("Waiting for your payment", page)
        self.assertIn("Bank account 123", page)
        self.assertNotIn("o_payment_form", page)
        self.assertIn("o_payment_form", self._page(booking, "/pay?other=1").text)

    def test_too_late(self):
        self._book(self.paid)
        booking = self._bookings(self.paid)
        booking.pay_until = "2020-01-01"
        self.assertIn("o_payment_form", self._page(booking).text)
        self._book(self.kind, email="other@example.com")
        page = self._page(booking).text
        self.assertIn("no longer free", page)
        self.assertNotIn("o_payment_form", page)
        with mute_logger("odoo.http"), self.assertRaises(JsonRpcException):
            self._pay(booking)
        self.assertFalse(booking.transaction_ids)

    def test_another_time(self):
        self._book(self.paid)
        booking = self._bookings(self.paid)
        page = self._post(f"/appointments/booking/{booking.token}/release")
        self.assertIn(f"/appointments/{self.paid.id}", page.url)
        self.assertEqual(booking.state, "cancelled")
        self.assertIn("Booked", self._book(self.kind).text)
        # The page of the first one is an ordinary cancelled one now
        self.assertIn("Cancelled", self._page(booking).text)

    def test_another_time_when_paid(self):
        self._book(self.paid)
        booking = self._bookings(self.paid)
        self._pay(booking)
        booking.transaction_ids._set_done()
        self._post(f"/appointments/booking/{booking.token}/release")
        self.assertEqual(booking.state, "unpaid")

    def _book_next(self, **data):
        """Another time, a day later."""
        self.start += timedelta(days=1)
        self.text = self.start.strftime("%Y-%m-%dT%H:%M")
        return self._book(self.paid, **data)

    def _states(self):
        return self._bookings(self.paid).sorted("id").mapped("state")

    def test_another_time_with_a_limit(self):
        """Away from the payment page without a word, and then another time."""
        self.paid.customer_limit = 1
        self._book(self.paid)
        first = self._bookings(self.paid)
        # In between something else, which the browser remembers as the last
        self._post(
            f"/appointments/{self.kind.id}/book",
            start=(self.start + timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            name="Carla", email="carla@example.com", key="0123456789",
        )  # fmt: skip
        self.assertEqual(self._bookings(self.kind).state, "booked")
        page = self._book_next()
        self.assertIn("o_payment_form", page.text)
        self.assertEqual(self._states(), ["cancelled", "unpaid"])
        self.assertFalse(first._is_to_pay())

    def test_a_limit_with_a_payment_on_its_way(self):
        """Not taken away. They get to see it, and can choose another time there."""
        self.paid.customer_limit = 1
        self._book(self.paid)
        booking = self._bookings(self.paid)
        self._pay(booking)
        page = self._book_next()
        self.assertTrue(page.url.endswith(f"/{booking.token}/pay"))
        self.assertIn("Choose Another Time", page.text)
        self.assertEqual(self._states(), ["unpaid"])
        booking.transaction_ids._set_error("Card refused")
        self._book_next()
        self.assertEqual(self._states(), ["cancelled", "unpaid"])

    def test_a_limit_of_somebody_else(self):
        """An address alone takes nothing from who has it, and shows nothing."""
        self.paid.customer_limit = 1
        self._book(self.paid)
        booking = self._bookings(self.paid)
        self.authenticate(None, None)
        page = self._book_next()
        self.assertIn("You have appointments already", page.text)
        self.assertNotIn(booking.token, page.text)
        self.assertEqual(self._states(), ["unpaid"])

    def test_a_limit_and_a_time_that_is_taken(self):
        """Nothing is given up for a time they do not get."""
        self.paid.customer_limit = 1
        self._book(self.paid)
        first = self._bookings(self.paid)
        key = "0123456789"
        start = self.start + timedelta(days=1)
        self.paid.user_ids.partner_id.tz = "Europe/Brussels"
        self.env["pan.appointment.booking"].create(
            {"type_id": self.kind.id, "start": start, "partner_id": self.ann.partner_id.id, "user_id": self.ann.id}
        )  # fmt: skip
        page = self._post(
            f"/appointments/{self.paid.id}/book",
            start=start.strftime("%Y-%m-%dT%H:%M"), name="Carla", email="carla@example.com", key=key,
        )  # fmt: skip
        self.assertIn("not free any more", page.text)
        self.assertEqual(first.state, "unpaid")

    def test_until_when_is_on_the_page_of_a_transfer(self):
        self._book(self.paid)
        booking = self._bookings(self.paid)
        self._pay(booking)
        booking.transaction_ids._set_pending()
        self.assertIn("This time is yours until", self._page(booking).text)

    def test_the_address_of_somebody_else(self):
        """Who types it sees neither their cards nor where they live."""
        self.method.support_tokenization = True
        self.provider.allow_tokenization = True
        user = self.env["res.users"].with_context(no_reset_password=True).create(
            {"name": "Vera Victim", "login": "vera-online", "password": "vera-online", "email": "vera@example.com",
             "street": "Secret Street 1", "city": "Hidden", "zip": "1234",
             "group_ids": [Command.set(self.env.ref("base.group_portal").ids)]}
        )  # fmt: skip
        card = self.env["payment.token"].create(
            {"provider_id": self.provider.id, "payment_method_id": self.method.id,
             "payment_details": "4242", "provider_ref": "x", "partner_id": user.partner_id.id}
        )  # fmt: skip
        self._book(self.paid, email="vera@example.com", name="Mallory")
        booking = self._bookings(self.paid)
        self.assertEqual(booking.partner_id, user.partner_id)
        page = self._page(booking).text
        self.assertNotIn("4242", page)
        with mute_logger("odoo.http"), self.assertRaises(JsonRpcException):
            self._pay(booking, flow="token", token_id=card.id)
        self._pay(booking, tokenization_requested=True)
        transaction = booking.transaction_ids
        self.assertFalse(transaction.partner_address or transaction.partner_city)
        self.assertEqual(transaction.partner_name, "Mallory")
        self.assertFalse(transaction.tokenize)
        self._done(transaction)
        self.assertNotIn("/my/invoices", self._page(booking, "").text)
        # And Vera does
        self.authenticate("vera-online", "vera-online")
        self.assertIn("/my/invoices", self._page(booking, "").text)

    def test_another_provider(self):
        """Only what is on the page."""
        self._book(self.paid)
        booking = self._bookings(self.paid)
        hidden = self.provider.copy({"is_published": False, "state": "test"})
        for params in (
            {"provider_id": hidden.id},
            {"payment_method_id": None},
            {"flow": "validation"},
        ):
            with mute_logger("odoo.http"), self.assertRaises(JsonRpcException):
                self._pay(booking, **params)
        self.assertFalse(booking.transaction_ids)

    def test_dutch_page(self):
        lang = self.env["res.lang"]._activate_lang("nl_NL")
        if "website" in self.env:
            self.env["website"].search([]).language_ids += lang
        self.env["ir.module.module"]._load_module_terms(
            ["pan_appointments", "pan_appointments_payment"], ["nl_NL"]
        )
        self._book(self.paid)
        booking = self._bookings(self.paid)
        page = self.url_open(
            f"/{lang.url_code}/appointments/booking/{booking.token}/pay"
        )
        self.assertIn("Andere tijd kiezen", page.text)
        self.assertIn("Deze tijd is voor jou tot", page.text)
