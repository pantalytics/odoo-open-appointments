# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time

from odoo.addons.pan_appointments.tests.common import NOW, MailCase, at
from odoo.exceptions import UserError
from odoo.tests import tagged

from .common import PayMixin


@tagged("post_install", "-at_install")
class TestMoney(PayMixin, MailCase):
    """What was paid stays known, however the appointment or the payment goes on."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_payment()
        cls.paid = cls._pay_type()

    def _paid(self, **vals):
        booking = self._online(self.paid, **vals)
        self._done(self._transaction(booking))
        self._mark()
        return booking

    def _pending(self, **vals):
        """A transfer that is on its way, and the customer knows how to pay."""
        booking = self._online(self.paid, **vals)
        transaction = self._transaction(booking)
        transaction._set_pending()
        transaction._post_process()
        self._mark()
        return booking, transaction

    # An appointment that is over

    def test_transfer_after_the_start(self):
        booking, transaction = self._pending()
        with freeze_time(at(2, 8, 1)):
            self._done(transaction)
        self.assertEqual(booking.state, "cancelled")
        self.assertFalse(booking.invoice_id)
        self.assertEqual(self._activities(booking), ["Paid too late"])
        self.assertEqual(booking._get_refund_due(), 60.5)
        self.assertIn("after the appointment", booking.cancel_reason)

    def test_paid_before_the_start_and_handled_after_it(self):
        """Odoo's scheduled action comes later than the customer."""
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        with freeze_time(at(2, 7, 59)):
            transaction._set_done()
        with freeze_time(at(2, 8, 1)):
            self.env["pan.appointment.booking"]._cron_release_unpaid()
            transaction._post_process()
        self.assertEqual(booking.state, "booked")
        self.assertEqual(booking.invoice_id.amount_residual, 0)
        self.assertFalse(booking.activity_ids)

    def test_a_transfer_is_waited_for_until_the_start(self):
        booking, _transaction = self._pending()
        self.assertEqual(booking.kept_until, at(2, 8))
        self.assertIn("9:00", booking._format_kept_until("en_US"))
        with freeze_time(at(2, 7, 59)):
            self.env["pan.appointment.booking"]._cron_release_unpaid()
            self.assertEqual(booking.state, "unpaid")
            self.assertTrue(booking._can_be_paid())
        with freeze_time(at(2, 8, 1)):
            self.assertFalse(booking._can_be_paid())
            self.env["pan.appointment.booking"]._cron_release_unpaid()
        self.assertEqual(booking.state, "cancelled")
        self.assertIn("on time", booking.cancel_reason)

    def test_how_long_is_in_the_mail(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        transaction._set_pending()
        transaction._post_process()
        body = self._mails(self.customer).body_html.replace("\u202f", " ")
        self.assertIn("Pay before", body)
        self.assertIn(booking._format_kept_until("en_US").replace("\u202f", " "), body)

    # Books that refuse the invoice

    def _without_invoice(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        with patch.object(
            type(booking), "_make_invoice", side_effect=UserError("Closed")
        ):
            self._done(transaction)
        self.assertEqual(booking.state, "booked")
        self.assertFalse(booking.invoice_id)
        return booking

    def test_no_invoice_is_no_refund(self):
        booking = self._without_invoice()
        self.assertEqual(booking._get_refund_due(), 0)

    def test_no_invoice_and_paid_twice(self):
        booking = self._online(self.paid)
        first, second = self._transaction(booking), self._transaction(booking)
        with patch.object(
            type(booking), "_make_invoice", side_effect=UserError("Closed")
        ):
            self._done(first)
        self._done(second)
        self.assertFalse(booking.invoice_id)
        self.assertEqual(
            self._activities(booking), ["Paid, without an invoice", "Paid twice"]
        )
        self.assertEqual(booking._get_refund_due(), 60.5)

    def test_no_invoice_and_cancelled(self):
        booking = self._without_invoice()
        booking._cancel("Ill")
        self.assertIn("Cancelled, was paid", self._activities(booking))
        self.assertEqual(booking._get_refund_due(), 0)

    # Cancelled by another door

    def test_deleted_in_the_calendar(self):
        booking = self._paid()
        booking.event_id.with_user(self.ann).unlink()
        self.assertEqual(booking.state, "cancelled")
        self.assertEqual(self._activities(booking), ["Cancelled, was paid"])
        self.assertIn("$ 60.50", self._note(booking))

    def _note(self, booking):
        return str(booking.activity_ids.note).replace("&nbsp;", " ")

    def test_archived_in_the_calendar(self):
        booking = self._paid()
        booking.event_id.active = False
        self.assertEqual(self._activities(booking), ["Cancelled, was paid"])

    def test_cancelled_over_rpc(self):
        booking = self._paid()
        office = self._user("office", "pan_appointments.group_user")
        booking.with_user(office).write({"state": "cancelled"})
        self.assertEqual(self._activities(booking), ["Cancelled, was paid"])
        # Once for each time it is cancelled
        booking.with_user(office).write({"state": "cancelled"})
        self.assertEqual(len(booking.activity_ids), 1)

    def test_cancelled_after_it_was_over(self):
        booking = self._paid()
        with freeze_time(at(2, 10)):
            booking.state = "no_show"
            booking.state = "cancelled"
        self.assertEqual(self._activities(booking), ["Cancelled, was paid"])

    def test_nothing_to_give_back(self):
        booking = self._book(self.paid)
        booking.state = "cancelled"
        self.assertFalse(booking.activity_ids)

    # Captured by hand

    def _authorized(self):
        Provider = type(self.provider)
        compute = Provider._compute_feature_support_fields

        def with_capture(providers):
            compute(providers)
            providers.support_manual_capture = "partial"

        patcher = patch.object(
            Provider, "_compute_feature_support_fields", with_capture
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        self.provider.invalidate_recordset(["support_manual_capture"])
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        transaction._set_authorized()
        transaction._post_process()
        self.assertEqual(booking.state, "unpaid")
        return booking, transaction

    def _capture(self, transaction, amount=None):
        child = transaction._capture(amount)
        child._set_done()
        return child

    def _assert_all_paid(self, booking):
        self.assertEqual(booking.state, "booked")
        self.assertEqual(booking.invoice_id.amount_residual, 0)
        self.assertEqual(booking.amount_paid, 60.5)
        self.assertEqual(booking._get_refund_due(), 0)
        self.assertFalse(booking.activity_ids)

    def test_captured(self):
        """The payment is of a transaction beneath ours, and Odoo's scheduled action does the newest first."""
        booking, transaction = self._authorized()
        child = self._capture(transaction)
        child._post_process()
        transaction._post_process()
        self._assert_all_paid(booking)

    def test_captured_and_ours_first(self):
        booking, transaction = self._authorized()
        child = self._capture(transaction)
        transaction._post_process()
        child._post_process()
        self._assert_all_paid(booking)

    def test_captured_in_parts(self):
        booking, transaction = self._authorized()
        self._capture(transaction, 20)._post_process()
        self.assertEqual(booking.state, "unpaid")
        self._capture(transaction, 40.5)._post_process()
        transaction._post_process()
        self._assert_all_paid(booking)

    def test_captured_too_late(self):
        booking, transaction = self._authorized()
        with freeze_time(at(2, 8, 1)):
            child = self._capture(transaction, 20)
            transaction._void(40.5)._set_canceled()
            (child | transaction)._post_process()
        self.assertEqual(booking.state, "cancelled")
        self.assertEqual(self._activities(booking), ["Paid too late"])
        # What came in, not what was asked
        self.assertIn("$ 20.00", self._note(booking))
        self.assertEqual(booking._get_refund_due(), 20)

    def test_a_reserved_payment_is_not_received(self):
        """The button is for a transfer. A payment on a card is captured on the payment itself."""
        booking, transaction = self._authorized()
        self.assertTrue(booking.is_waiting)
        self.assertFalse(booking.is_pending)
        other, _transaction = self._pending(start=at(2, 9))
        self.assertTrue(other.is_pending)

    # Handled a second time

    def test_handled_again(self):
        booking, transaction = self._pending()
        transaction._post_process()
        self.assertFalse(self._mails(self.customer))
        booking.state = "cancelled"
        with patch.object(
            type(transaction), "_create_payment", side_effect=UserError("Closed")
        ):
            self._done(transaction)
        told = self._activities(booking)
        transaction._post_process()
        self.assertEqual(self._activities(booking), told)

    # The office changes what is not paid yet

    def test_move_onto_a_taken_time(self):
        booking = self._online(self.paid)
        self._online(self.kind, start=at(2, 9), partner_id=self.other.id)
        office = self._user("office", "pan_appointments.group_user")
        with self.assertRaisesRegex(UserError, "another appointment"):
            booking.with_user(office).start = at(2, 9)

    def test_give_it_to_somebody_who_is_busy(self):
        booking = self._online(self.paid)
        self._book(user_id=self.bob.id, partner_id=self.other.id)
        with self.assertRaisesRegex(UserError, "another appointment"):
            booking.user_id = self.bob

    def test_move_when_it_is_not_kept_any_more(self):
        """Nobody has the time then, so there is nothing to refuse."""
        booking = self._online(self.paid)
        self._online(self.kind, start=at(2, 9), partner_id=self.other.id)
        with freeze_time(NOW + timedelta(minutes=20)):
            booking.start = at(2, 9)
        self.assertEqual(booking.start, at(2, 9))

    def test_a_move_is_told_to_who_waits(self):
        booking, transaction = self._pending()
        booking.start = at(2, 9)
        self.assertTrue(self._subject(self.customer).startswith("Moved"))
        self.assertIn("10:00", self._subject(self.customer))
        self._mark()
        self._done(transaction)
        self.assertEqual((booking.state, booking.start), ("booked", at(2, 9)))

    def test_a_move_is_not_told_to_who_only_looks(self):
        booking = self._online(self.paid)
        booking.start = at(2, 9)
        self.assertFalse(self._mails())

    def test_another_address_of_who_waits(self):
        """Their link stopped, so they get the new one."""
        booking, transaction = self._pending()
        token = booking.token
        booking.email = "carla@new.example.com"
        self.assertNotEqual(booking.token, token)
        mail = self._mails()
        self.assertEqual(mail.email_to, "carla@new.example.com")
        self.assertIn(booking.token, mail.body_html)
        self.assertIn(transaction.reference, mail.body_html)

    def test_booked_while_closed(self):
        """Who still pays by transfer has to be called as well."""
        room = self._resource()
        kind = self._pay_type(
            based_on="resources", user_ids=[], resource_ids=[(6, 0, room.ids)]
        )
        booking = self._online(kind)
        action = (
            self.env["pan.appointment.close"]
            .create({"resource_ids": room.ids, "start": at(2, 0), "stop": at(3, 0)})
            .action_apply()
        )
        self.assertEqual(action.get("domain"), [("id", "in", booking.ids)])

    # The invoice

    def test_salesperson(self):
        booking = self._online(self.paid)
        public = self.env.ref("base.public_user")
        transaction = self._transaction(booking)
        transaction._set_done()
        transaction.with_user(public).sudo()._post_process()
        self.assertEqual(booking.invoice_id.invoice_user_id, self.ann)
        self.assertFalse(
            self._mails(self.ann.partner_id).filtered(
                lambda m: m.model == "account.move"
            )
        )

    def test_nobody_is_the_salesperson(self):
        company = self.env["res.company"].create({"name": "Elsewhere"})
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        self.ann.write({"company_ids": [(6, 0, company.ids)], "company_id": company.id})
        transaction._set_done()
        public = self.env.ref("base.public_user")
        transaction.with_user(public).sudo()._post_process()
        self.assertTrue(booking.invoice_id)
        self.assertFalse(booking.invoice_id.invoice_user_id)
