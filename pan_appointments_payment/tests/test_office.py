# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta
from unittest.mock import patch

from freezegun import freeze_time
from lxml import etree

from odoo.addons.pan_appointments.tests.common import NOW, MailCase, at
from odoo.addons.pan_appointments_payment import uninstall_hook
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import mute_logger
from odoo.tools.safe_eval import safe_eval

from .common import PayMixin

LATE = NOW + timedelta(minutes=20)


@tagged("post_install", "-at_install")
class TestOffice(PayMixin, MailCase):
    """What the office still has to do, and what it does afterwards."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_payment()
        cls.paid = cls._pay_type()
        cls.office = cls._user(
            "office", "pan_appointments.group_user,account.group_account_invoice"
        )

    def _news(self, booking, state):
        """A payment with this news, handled."""
        transaction = self._transaction(booking)
        getattr(transaction, f"_set_{state}")()
        transaction._post_process()
        return transaction

    def _authorized(self, **vals):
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
        booking = self._online(self.paid, **vals)
        return booking, self._news(booking, "authorized")

    # Payment Received

    def _has_button(self, booking):
        view = booking.with_user(self.office).get_view(view_type="form")["arch"]
        (button,) = etree.fromstring(view).xpath(
            "//button[@name='action_payment_received']"
        )
        values = {"state": booking.state, "is_pending": booking.is_pending}
        return not safe_eval(button.get("invisible"), values)

    def test_received_after_it_was_cancelled(self):
        booking = self._online(self.paid, start=at(8, 8))
        self._news(booking, "pending")
        self.assertTrue(self._has_button(booking))
        with freeze_time(NOW + timedelta(days=3, minutes=1)):
            self.env["pan.appointment.booking"]._cron_release_unpaid()
            self.assertEqual(booking.state, "cancelled")
            self.assertTrue(self._has_button(booking))
            booking.with_user(self.office).action_payment_received()
        self.assertEqual(booking.state, "booked")
        self.assertFalse(self._has_button(booking))

    def test_received_after_another_payment(self):
        booking = self._online(self.paid)
        self._news(booking, "pending")
        self._news(booking, "done")
        self.assertEqual(booking.state, "booked")
        self.assertTrue(self._has_button(booking))
        booking.with_user(self.office).action_payment_received()
        self.assertEqual(self._activities(booking), ["Paid twice"])

    # Open again

    def _paid_too_late(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        booking.state = "cancelled"
        self._done(transaction)
        self.assertEqual(self._activities(booking), ["Paid too late"])
        self._mark()
        return booking, transaction

    def test_open_again_with_what_came_in_late(self):
        booking, transaction = self._paid_too_late()
        mine = booking.with_user(self.office)
        mine.write({"start": at(2, 9), "state": "booked"})
        self.assertTrue(booking.is_paid)
        self.assertEqual(booking._get_refund_due(), 0)
        invoice = booking.invoice_id
        self.assertEqual((invoice.state, invoice.amount_total), ("posted", 60.5))
        self.assertEqual(invoice.amount_residual, 0)
        self.assertEqual(transaction.payment_id.reconciled_invoice_ids, invoice)
        self.assertFalse(booking.activity_ids)
        subjects = self._mails(self.customer).mapped("subject")
        self.assertEqual(sorted(s.split(":")[0] for s in subjects), ["Booked", "Paid"])
        # And cancelled once more, and open once more
        mine.write({"state": "cancelled"})
        self.assertEqual(self._activities(booking), ["Cancelled, was paid"])
        mine.action_book_again()
        self.assertFalse(booking.activity_ids)
        self.assertEqual(booking.invoice_id, invoice)
        self.assertEqual(
            self.env["account.move"].search_count(
                [("invoice_origin", "=", transaction.reference)]
            ),
            1,
        )

    def test_open_again_after_it_was_given_back(self):
        booking, transaction = self._paid_too_late()
        refund = transaction._create_child_transaction(60.5, is_refund=True)
        self._done(refund)
        booking.state = "booked"
        self.assertFalse(booking.is_paid)
        self.assertFalse(booking.invoice_id)

    def test_open_again_after_two_payments(self):
        booking = self._online(self.paid)
        first, second = self._transaction(booking), self._transaction(booking)
        booking.state = "cancelled"
        self._done(first)
        self._done(second)
        booking.state = "booked"
        self.assertEqual(self._activities(booking), ["Paid too much"])
        self.assertIn("60.50", str(booking.activity_ids.note))
        self.assertEqual(booking.invoice_id.amount_residual, 0)
        self.assertEqual(booking._get_refund_due(), 60.5)

    def test_given_back_after_capture(self):
        booking, transaction = self._authorized()
        child = transaction._capture()
        child._set_done()
        (child | transaction)._post_process()
        self.assertEqual(booking.amount_paid, 60.5)
        self._done(child._create_child_transaction(60.5, is_refund=True))
        self.assertEqual(booking.amount_paid, 0)
        self.assertEqual(transaction._pan_get_kept(), 0)

    # Reserved, not received

    def test_reserved_is_told_to_the_office(self):
        booking, transaction = self._authorized()
        self.assertEqual(self._activities(booking), ["Capture the payment"])
        self.assertEqual(booking.activity_ids.user_id, self.ann)
        transaction._post_process()
        self.assertEqual(len(booking.activity_ids), 1)

    def test_the_job_leaves_what_is_reserved(self):
        booking, _transaction = self._authorized(start=at(8, 8))
        self._mark()
        for moment in (NOW + timedelta(days=4), at(8, 9)):
            with freeze_time(moment):
                self.env["pan.appointment.booking"]._cron_release_unpaid()
                self.assertEqual(booking._is_kept(), moment < at(8, 8))
            self.assertEqual(booking.state, "unpaid")
        self.assertFalse(self._mails(self.customer))
        self.assertEqual(self._activities(booking), ["Capture the payment"])

    def test_cancelled_while_reserved(self):
        booking, transaction = self._authorized()
        booking.with_user(self.office).write({"state": "cancelled"})
        self.assertEqual(self._activities(booking), ["Void the payment"])
        self.assertTrue(self._subject(self.customer).startswith("Cancelled"))
        self.assertNotIn("payment", self._mails(self.customer).body_html)
        booking.state = "booked"
        self.assertEqual(self._activities(booking), ["Capture the payment"])
        booking.event_id.unlink()
        self.assertEqual(self._activities(booking), ["Void the payment"])
        transaction._void()._set_canceled()
        self.assertEqual(transaction.state, "cancel")
        self.assertFalse(booking.activity_ids)

    def test_reserved_after_somebody_else_took_it(self):
        booking = self._online(self.paid)
        transaction = self._transaction(booking)
        with freeze_time(LATE):
            self._online(self.kind, partner_id=self.other.id)
            self.provider.support_manual_capture = "partial"
            transaction._set_authorized()
            transaction._post_process()
        self.assertEqual(booking.state, "cancelled")
        self.assertFalse(booking._is_to_pay())
        self.assertEqual(self._activities(booking), ["Void the payment"])

    def test_reserved_next_to_what_is_paid(self):
        booking, _transaction = self._authorized()
        other = self.env["payment.transaction"].create(
            {
                "provider_id": self.provider.id,
                "payment_method_id": self.method.id,
                "reference": "other tab",
                "amount": 60.5,
                "currency_id": booking.currency_id.id,
                "partner_id": booking.partner_id.id,
                "operation": "online_direct",
                "pan_booking_id": booking.id,
            }
        )
        self._done(other)
        self.assertEqual(booking.state, "booked")
        self.assertEqual(self._activities(booking), ["Void the payment"])

    # Another number of people

    def _for_two(self, **vals):
        self.paid.write(
            {"manage_capacity": True, "user_capacity": 9, "price_per": "place"}
        )
        booking = self._online(self.paid, places=2, **vals)
        self.assertEqual((booking.quantity, booking.amount_total), (2, 121))
        return booking

    def test_more_people(self):
        booking = self._for_two()
        self.product.list_price = 80
        self.paid.price_per = "booking"
        booking.with_user(self.office).places = 3
        self.assertEqual(
            (booking.quantity, booking.amount_total, booking.amount_tax),
            (3, 181.5, 31.5),
        )
        # Together with another time
        booking.with_user(self.office).write({"start": at(2, 9), "places": 4})
        self.assertEqual((booking.quantity, booking.amount_total), (4, 242))
        self._done(self._transaction(booking))
        self.assertEqual(booking.invoice_id.amount_total, 242)
        self.assertEqual(booking.invoice_id.amount_residual, 0)

    def test_one_price_for_everybody(self):
        self.paid.write({"manage_capacity": True, "user_capacity": 9})
        booking = self._online(self.paid, places=2)
        self._news(booking, "pending")
        booking.places = 3
        self.assertEqual((booking.quantity, booking.amount_total), (1, 60.5))

    def test_more_people_while_paying(self):
        for number, state in enumerate(("pending", "done")):
            booking = self._for_two(start=at(3 + number, 8))
            self._news(booking, state)
            with self.assertRaisesRegex(UserError, "payment for 2 people"):
                booking.with_user(self.office).places = 3
            booking.note = "Not about people"
            booking.places = 2
        booking, _transaction = self._authorized(start=at(5, 8), places=2)
        with self.assertRaisesRegex(UserError, "payment for 2 people"):
            booking.places = 3

    def test_paid_with_the_price_of_before(self):
        booking = self._for_two()
        transaction = self._transaction(booking)
        booking.places = 1
        self._done(transaction)
        self.assertEqual(self._activities(booking), ["Paid too much"])
        self.assertEqual(booking._get_refund_due(), 60.5)

    # The module goes

    def test_uninstall(self):
        booked = self._online(self.paid)
        self._transaction(booked)._set_done()
        pending = self._online(self.paid, start=at(2, 9))
        self._news(pending, "pending")
        reserved, transaction = self._authorized(start=at(2, 10))
        link = self.env["pan.appointment.invite"].create({"type_ids": self.paid.ids})
        both = self.env["pan.appointment.invite"].create(
            {"type_ids": [Command.set((self.paid | self.kind).ids)]}
        )
        self.paid.is_published = True
        self.kind.is_published = True
        uninstall_hook(self.env)
        self.assertEqual(booked.state, "booked")
        self.assertEqual(booked.invoice_id.amount_residual, 0)
        self.assertFalse(self.paid.is_published)
        self.assertTrue(self.kind.is_published)
        self.assertFalse(link.active)
        self.assertEqual(both.type_ids, self.kind)
        self.assertFalse((booked | pending | reserved).activity_ids)
        activities = self.customer.activity_ids.sorted("id")
        self.assertEqual(
            activities.mapped("summary"),
            ["Payment on its way", "Capture or void the payment"],
        )
        self.assertIn(transaction.reference, str(activities[-1].note))
        self.assertEqual(activities.user_id, self.ann)

    @mute_logger("odoo.addons.pan_appointments_payment")
    def test_uninstall_with_the_app(self):
        """The appointments go too, and with them what hangs on them."""
        booking, _transaction = self._paid_too_late()
        other = self._online(self.paid, start=at(2, 9))
        self._transaction(other)._set_done()
        self.env["ir.module.module"]._get("pan_appointments").state = "to remove"
        with patch.object(type(other), "_payment_done", side_effect=ValueError):
            uninstall_hook(self.env)
        self.env.invalidate_all()
        self.assertFalse(booking.activity_ids)
        summaries = self.customer.activity_ids.mapped("summary")
        self.assertEqual(len(summaries), 2)
        self.assertIn("Paid too late: Carla", " ".join(summaries))
        self.assertIn("Payment on its way", summaries)
