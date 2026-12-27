# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta
from unittest.mock import patch

from odoo import fields
from odoo.addons.pan_appointments.tests import test_concurrent
from odoo.exceptions import UserError
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestPayConcurrent(test_concurrent.TestConcurrent):
    """Payments and customers at the same moment, each in a committed transaction of their own."""

    # Those of the module itself run there
    test_one_person = test_two_people = test_two_types_of_one_person = None
    test_shared_room = test_moving_and_booking = test_moving_and_cancelling = None

    def setUp(self):
        super().setUp()
        with self.transaction() as env:
            product = env["product.product"].create(
                {"name": self.name, "type": "service", "list_price": 50, "taxes_id": []}
            )
            env["pan.appointment.type"].browse(self.person).write(
                {"has_payment": True, "product_id": product.id}
            )
            self.product_id = product.id

    def clean(self):
        with self.transaction() as env:
            kinds = env["pan.appointment.type"].search([("name", "like", self.name)])
            bookings = env["pan.appointment.booking"].search(
                [("type_id", "in", kinds.ids)]
            )
            moves = bookings.invoice_id
            bookings.transaction_ids.unlink()
            moves.unlink()
            kinds.has_payment = False
            kinds.product_id = False
            env["product.product"].browse(self.product_id).unlink()
        super().clean()

    def _unpaid(self, late=False, count=1):
        with self.transaction() as env:
            booking = env["pan.appointment.booking"].browse(self.book(self.person)(env))
            self.assertEqual(booking.state, "unpaid")
            transactions = env["payment.transaction"].create(
                [
                    {
                        "provider_id": env["payment.provider"].search([], limit=1).id,
                        "payment_method_id": env.ref(
                            "payment.payment_method_unknown"
                        ).id,
                        "reference": f"{self.name} {number}",
                        "amount": 50,
                        "currency_id": booking.currency_id.id,
                        "partner_id": booking.partner_id.id,
                        "state": "done",
                        "pan_booking_id": booking.id,
                    }
                    for number in range(count)
                ]
            )
            if late:
                booking.pay_until = fields.Datetime.now() - timedelta(minutes=1)
            return booking.id, transactions.ids

    def _pay(self, transaction_id):
        def call(env):
            transaction = env["payment.transaction"].browse(transaction_id)
            transaction.pan_booking_id._as_customer()._payment_done(transaction)
            return transaction.pan_booking_id.state

        return call

    def _together(self, *calls):
        """With an invoice that can be deleted afterwards."""

        def make_invoice(booking, transaction):
            booking.invoice_id = booking.env["account.move"].create(
                {"move_type": "out_invoice", "partner_id": booking.partner_id.id}
            )

        with (
            patch.object(
                self.registry["pan.appointment.booking"], "_make_invoice", make_invoice
            ),
            patch.object(
                self.registry["pan.appointment.booking"],
                "_get_invoice_url",
                lambda booking: "",
            ),
        ):
            return self.together(*calls)

    def test_paid_twice_at_once(self):
        """Two tabs, two payments, one moment: one is booked and the other goes back."""
        booking_id, ids = self._unpaid(count=2)
        self.assertEqual(self._together(*map(self._pay, ids)), ["booked", "booked"])
        with self.transaction() as env:
            booking = env["pan.appointment.booking"].browse(booking_id)
            self.assertEqual(booking.activity_ids.mapped("summary"), ["Paid twice"])
            invoices = env["account.move"].search(
                [("partner_id", "=", self.partner_id)]
            )
            self.assertEqual(invoices, booking.invoice_id)

    def test_paid_late_and_booked_by_another(self):
        booking_id, ids = self._unpaid(late=True)
        paid, other = self._together(self._pay(ids[0]), self.book(self.two))
        self.assertIsInstance(other, int, other)
        with self.transaction() as env:
            Booking = env["pan.appointment.booking"]
            mine, theirs = Booking.browse([booking_id, other])
            self.assertEqual(mine.state, paid)
            if paid == "booked":
                self.assertNotEqual(mine.user_id, theirs.user_id)
            else:
                self.assertEqual(mine.activity_ids.summary, "Paid too late")

    def test_two_customers_who_want_to_pay(self):
        results = self.together(*[self.book(self.person)] * 3)
        self.assertEqual(sum(isinstance(r, int) for r in results), 1, results)
        self.assertEqual(sum(isinstance(r, UserError) for r in results), 2, results)
