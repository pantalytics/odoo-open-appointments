# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from freezegun import freeze_time

from odoo.addons.pan_appointments.models.booking_places import SlotTaken
from odoo.addons.pan_appointments.tests.common import NOW, MailCase, at
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import PayMixin


@tagged("post_install", "-at_install")
class TestPay(PayMixin, MailCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_payment()
        cls.paid = cls._pay_type()

    def test_not_booked_before_it_is_paid(self):
        booking = self._online(self.paid)
        self.assertEqual(booking.state, "unpaid")
        self.assertEqual(booking.amount_total, 60.5)
        self.assertFalse(booking.event_id)
        self.assertFalse(self._mails())
        self.assertFalse(
            self.env["mail.notification"].search(
                [("mail_message_id.res_id", "=", booking.id)]
            )
        )
        with self.assertRaises(SlotTaken):
            self._online(self.paid, partner_id=self.other.id)
        # Nor for a colleague, or another type with the same person
        self.assertNotIn("02 09:00", self._starts())

    def test_free_again(self):
        booking = self._online(self.paid)
        with freeze_time(NOW + timedelta(minutes=14)):
            self.assertNotIn("02 09:00", self._starts())
        with freeze_time(NOW + timedelta(minutes=16)):
            self.assertIn("02 09:00", self._starts())
            self.assertEqual(self._online(self.kind).state, "booked")
            self.env["pan.appointment.booking"]._cron_release_unpaid()
        self.assertEqual(booking.state, "cancelled")
        self.assertFalse(self._mails().filtered(lambda m: m.res_id == booking.id))

    def test_paid(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        transaction._set_done()
        self.assertEqual(booking.state, "unpaid")
        transaction._post_process()
        self.assertEqual(booking.state, "booked")
        self.assertTrue(booking.event_id)
        invoice = booking.invoice_id
        self.assertEqual((invoice.state, invoice.amount_total), ("posted", 60.5))
        self.assertEqual(invoice.amount_residual, 0)
        self.assertEqual(invoice.partner_id, self.customer)
        self.assertEqual(invoice.invoice_line_ids.tax_ids, self.tax)
        self.assertIn("Advice", invoice.invoice_line_ids.name)
        self.assertEqual(transaction.payment_id.reconciled_invoice_ids, invoice)
        self.assertEqual(booking.amount_paid, 60.5)
        subjects = self._mails(self.customer).mapped("subject")
        self.assertEqual(sorted(s.split(":")[0] for s in subjects), ["Booked", "Paid"])
        self.assertFalse(booking.activity_ids)

    def test_told_twice(self):
        """The webhook and the return page, in any order, and the cron after them."""
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        self._done(transaction)
        invoice, last = booking.invoice_id, len(self._mails())
        self._done(transaction)
        with mute_logger("odoo.addons.payment.models.payment_transaction"):
            transaction._set_pending()
        self.env["payment.transaction"]._cron_post_process()
        self.assertEqual(booking.invoice_id, invoice)
        self.assertEqual(len(self._mails()), last)
        self.assertEqual(
            self.env["account.move"].search_count(
                [("invoice_origin", "=", transaction.reference)]
            ),
            1,
        )
        self.assertFalse(booking.activity_ids)

    def test_never_back(self):
        """The browser is closed: the cron books, and nobody gets the time before that."""
        booking = self._online(self.paid)
        self._transaction(booking)._set_done()
        with freeze_time(NOW + timedelta(hours=2)):
            self.assertNotIn("02 09:00", self._starts())
            self.env["pan.appointment.booking"]._cron_release_unpaid()
            self.assertEqual(booking.state, "unpaid")
            booking.transaction_ids._post_process()
        self.assertEqual(booking.state, "booked")

    def test_try_again(self):
        booking = self._online(self.paid)
        first = self._transaction(booking)
        first._set_error("No")
        first._post_process()
        self.assertEqual(booking.state, "unpaid")
        with freeze_time(NOW + timedelta(minutes=10)):
            second = self._transaction(booking)
        self.assertEqual(booking.pay_until, NOW + timedelta(minutes=25))
        self._done(second)
        self.assertEqual(booking.state, "booked")
        self.assertEqual(booking.amount_paid, 60.5)
        self.assertEqual(second.invoice_ids, booking.invoice_id)
        self.assertFalse(first.invoice_ids)

    def test_bank_transfer(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        transaction._set_pending()
        transaction._post_process()
        self.assertEqual(booking.state, "unpaid")
        self.assertTrue(self._subject(self.customer).startswith("To pay"))
        self.assertIn(transaction.reference, self._mails(self.customer).body_html)
        with freeze_time(NOW + timedelta(hours=20)):
            self.assertNotIn("02 09:00", self._starts())
        self._done(transaction)
        self.assertEqual(booking.state, "booked")

    def test_bank_transfer_that_does_not_come(self):
        booking = self._online(self.paid, start=at(8, 8))
        transaction = self._transaction(booking)
        transaction._set_pending()
        transaction._post_process()
        self._mark()
        with freeze_time(NOW + timedelta(days=3, minutes=1)):
            self.env["pan.appointment.booking"]._cron_release_unpaid()
            self.assertEqual(booking.state, "cancelled")
            self.assertIn("did not come in", self._mails(self.customer).body_html)
            # And then it does, with the time still free
            self._done(transaction)
        self.assertEqual(booking.state, "booked")
        self.assertTrue(booking.event_id.active)
        self.assertFalse(booking.activity_ids)

    def test_transfer_refused(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        transaction._set_pending()
        self.assertGreater(booking.pay_until, NOW + timedelta(days=2))
        transaction._set_canceled()
        self.assertEqual(booking.pay_until, NOW + timedelta(minutes=15))

    def test_received_by_hand(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        transaction._set_pending()
        transaction._post_process()
        clerk = self._user(
            "clerk", "pan_appointments.group_user,account.group_account_invoice"
        )
        booking.with_user(clerk).action_payment_received()
        self.assertEqual(booking.state, "booked")
        self.assertEqual(booking.invoice_id.amount_residual, 0)

    def test_confirmed_by_hand(self):
        """Paid first, and then a request like any other."""
        self.paid.auto_confirm = False
        booking = self._online(self.paid)
        self._done(self._transaction(booking))
        self.assertEqual(booking.state, "request")
        booking.with_user(self.ann).action_confirm()
        self.assertEqual(booking.state, "booked")

    def test_move_is_not_paid_again(self):
        booking = self._online(self.paid)
        self._done(self._transaction(booking))
        booking.with_context(pan_online=True)._move_online(at(2, 9), None)
        self.assertEqual((booking.state, booking.start), ("booked", at(2, 9)))
        self.assertEqual(len(booking.transaction_ids), 1)

    def test_a_colleague_books_without_payment(self):
        booking = self._book(self.paid)
        self.assertEqual(booking.state, "booked")
        self.assertFalse(booking.amount_total)

    def test_limit_counts_who_is_paying(self):
        Booking = self.env["pan.appointment.booking"]
        booking = self._online(self.paid)
        open_ones = Booking._get_holding_domain(("request", "booked"))
        self.assertIn(booking, Booking.search(open_ones))
        with freeze_time(NOW + timedelta(minutes=16)):
            open_ones = Booking._get_holding_domain(("request", "booked"))
            self.assertNotIn(booking, Booking.search(open_ones))

    def test_two_companies(self):
        """The invoice is of the company of the type, whoever is logged in."""
        company = self.env["res.company"].create(
            {"name": "Second", "email": "second@example.com", "country_id": self.env.ref("base.us").id}
        )  # fmt: skip
        self.ann.company_ids |= company
        self._set_up_payment(company)
        kind = self._pay_type(company_id=company.id)
        booking = self._online(kind)
        self._done(self._transaction(booking))
        self.assertEqual(booking.state, "booked")
        self.assertEqual(booking.invoice_id.company_id, company)
        self.assertEqual(booking.invoice_id.amount_residual, 0)
        self.assertEqual(booking.transaction_ids.payment_id.company_id, company)
