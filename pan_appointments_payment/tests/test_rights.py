# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import AppointmentCase
from odoo.exceptions import AccessError
from odoo.tests import tagged

from .common import PayMixin


@tagged("post_install", "-at_install")
class TestRights(PayMixin, AppointmentCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_payment()
        cls.paid = cls._pay_type()
        cls.office = cls._user("office", "pan_appointments.group_user")

    def test_nobody_writes_a_payment(self):
        booking = self._online(self.paid).with_user(self.office)
        for vals in (
            {"amount_total": 1},
            {"price_unit": 1},
            {"pay_until": "2027-04-01 00:00:00"},
            {"paid_state": "booked"},
            {"state": "unpaid"},
            {"transaction_ids": []},
        ):
            with self.assertRaises(AccessError, msg=vals):
                booking.write(vals)
            with self.assertRaises(AccessError, msg=vals):
                self.env["pan.appointment.booking"].with_user(self.office).create(
                    {"type_id": self.kind.id, "start": "2027-03-02 09:00:00",
                     "partner_id": self.customer.id, **vals}
                )  # fmt: skip

    def test_nor_by_a_default(self):
        booking = (
            self.env["pan.appointment.booking"]
            .with_user(self.office)
            .with_context(
                default_amount_total=9, default_state="unpaid",
                default_pay_until="2027-04-01 00:00:00",
            )
            .create(
                {"type_id": self.kind.id, "start": "2027-03-02 09:00:00", "partner_id": self.customer.id}
            )
        )  # fmt: skip
        self.assertEqual((booking.state, booking.amount_total), ("booked", 0))
        self.assertFalse(booking.pay_until)

    def test_who_does_not_do_invoices(self):
        booking = self._online(self.paid)
        self._transaction(booking)._set_pending()
        with self.assertRaises(AccessError):
            booking.with_user(self.office).action_payment_received()
        self._done(booking.transaction_ids)
        mine = booking.with_user(self.office)
        self.assertEqual(mine.amount_paid, 60.5)
        with self.assertRaises(AccessError):
            mine.read(["invoice_id"])
        with self.assertRaises(AccessError):
            mine.read(["transaction_ids"])
        # The whole form opens, and the person may cancel without a right to invoices
        mine.get_views([(False, "form"), (False, "list")])
        mine._check_handle()._cancel()
        self.assertEqual(self._activities(booking), ["Cancelled, was paid"])

    def test_somebody_elses(self):
        booking = self._online(self.paid)
        with self.assertRaises(AccessError):
            booking.with_user(self.bob).action_book_unpaid()

    def test_import(self):
        """Migrate brings types before their product, and bookings as they were."""
        Type = self.env["pan.appointment.type"].with_context(
            pan_appointment_import=True
        )
        kind = Type.create({"name": "Old", "has_payment": True})
        self.assertIsNone(kind._get_price())
        self.assertEqual(self._online(self.paid).state, "unpaid")
