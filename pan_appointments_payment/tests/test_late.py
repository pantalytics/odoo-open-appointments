# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo.addons.pan_appointments.tests.common import NOW, MailCase, at
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PayMixin

LATE = NOW + timedelta(minutes=20)


@tagged("post_install", "-at_install")
class TestLate(PayMixin, MailCase):
    """Never paid without anybody knowing."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_payment()
        cls.paid = cls._pay_type()

    def _assert_refund(self, booking, transaction, summary):
        self.assertIn(summary, self._activities(booking))
        self.assertIn(
            "You get your money back",
            " ".join(self._mails(self.customer).mapped("subject")),
        )
        self.assertEqual(booking._get_refund_due(), 60.5)
        # The money is in the books, on the customer and on no invoice
        self.assertIn(transaction.payment_id.state, ("in_process", "paid"))
        self.assertFalse(transaction.payment_id.reconciled_invoice_ids)

    def test_still_free(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        with freeze_time(LATE):
            self.env["pan.appointment.booking"]._cron_release_unpaid()
            self._done(transaction)
        self.assertEqual(booking.state, "booked")
        self.assertFalse(booking.activity_ids)

    def test_taken(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        with freeze_time(LATE):
            other = self._online(self.kind, partner_id=self.other.id)
            self._done(transaction)
        self.assertEqual((booking.state, other.state), ("cancelled", "booked"))
        self.assertFalse(booking.invoice_id)
        self._assert_refund(booking, transaction, "Paid too late")
        self.assertEqual(booking.activity_ids.user_id, self.ann)

    def test_something_else_in_the_agenda(self):
        """Not a booking, but the person has no time."""
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        self.env["calendar.event"].create(
            {"name": "Dentist", "start": at(2, 8), "stop": at(2, 9), "user_id": self.ann.id,
             "partner_ids": [(6, 0, self.ann.partner_id.ids)]}
        )  # fmt: skip
        with freeze_time(LATE):
            self._done(transaction)
        self.assertEqual(booking.state, "cancelled")
        self._assert_refund(booking, transaction, "Paid too late")

    def test_after_the_appointment(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        with freeze_time(at(2, 8, 30)):
            self._done(transaction)
        self.assertEqual(booking.state, "cancelled")
        self._assert_refund(booking, transaction, "Paid too late")

    def test_cancelled_while_paying(self):
        """They chose another time in one tab and paid in the other."""
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        booking.state = "cancelled"
        self.assertFalse(self._mails())
        self._done(transaction)
        self.assertEqual(booking.state, "cancelled")
        self._assert_refund(booking, transaction, "Paid too late")

    def test_two_tabs(self):
        booking = self._online(self.paid)
        first, second = self._transaction(booking), self._transaction(booking)
        self._done(first)
        self._done(second)
        self.assertEqual(booking.state, "booked")
        self.assertEqual(booking.amount_paid, 121)
        self._assert_refund(booking, second, "Paid twice")

    def test_no_more_tries(self):
        booking = self._online(self.paid)
        self._done(self._transaction(booking))
        with self.assertRaisesRegex(UserError, "paid or cancelled"):
            self._transaction(booking)
        other = self._online(self.paid, start=at(2, 9))
        for _i in range(10):
            self._transaction(other)
        with self.assertRaisesRegex(UserError, "Too many"):
            self._transaction(other)

    def test_try_when_taken(self):
        booking = self._online(self.paid)
        with freeze_time(LATE):
            self.assertTrue(booking._can_be_paid())
            self._online(self.kind, partner_id=self.other.id)
            self.assertFalse(booking._can_be_paid())
            with self.assertRaisesRegex(UserError, "not free"):
                booking._start_payment()

    def test_a_colleague_booked_it_already(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        user = self._user("office", "pan_appointments.group_user")
        booking.with_user(user).action_book_unpaid()
        self.assertEqual(booking.state, "booked")
        self.assertFalse(booking.invoice_id)
        self._done(transaction)
        self.assertEqual(booking.invoice_id.amount_residual, 0)
        self.assertFalse(booking.activity_ids)

    def test_no_invoice_possible(self):
        """An error in the books costs nobody an appointment, and is not silent."""
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        Move = type(self.env["account.move"])
        with patch.object(Move, "action_post", side_effect=UserError("Closed")):
            self._done(transaction)
        self.assertEqual(booking.state, "booked")
        self.assertFalse(booking.invoice_id)
        self.assertIn("Paid, without an invoice", self._activities(booking))

    def test_no_payment_possible(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        with patch.object(
            type(transaction), "_create_payment", side_effect=UserError("Closed")
        ):
            self._done(transaction)
        self.assertEqual(booking.state, "booked")
        self.assertTrue(transaction.is_post_processed)
        self.assertIn("Paid, not in the books", self._activities(booking))

    def test_cancelled_after_paying(self):
        booking = self._online(self.paid)
        self._done(self._transaction(booking))
        booking.with_context(pan_online=True)._cancel("Ill")
        self.assertEqual(booking.state, "cancelled")
        self.assertEqual(self._activities(booking), ["Cancelled, was paid"])
        # The company decides, so the page does not promise it
        self.assertEqual(booking._get_refund_due(), 0)

    def test_given_back(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        booking.state = "cancelled"
        self._done(transaction)
        refund = transaction._create_child_transaction(60.5, is_refund=True)
        refund._set_done()
        refund._post_process()
        self.assertEqual(booking.amount_paid, 0)
        self.assertEqual(booking._get_refund_due(), 0)

    def test_nobody_responsible(self):
        """The person left. A manager hears of it."""
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        booking.state = "cancelled"
        self.ann.active = False
        self._done(transaction)
        self.assertTrue(booking.activity_ids.user_id.active)

    def test_delete(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        booking.state = "cancelled"
        with self.assertRaisesRegex(UserError, "may still pay"):
            booking.unlink()
        transaction._set_canceled()
        booking.unlink()
        self.assertTrue(transaction.exists())
