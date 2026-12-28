# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import AppointmentCase
from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import tagged

from .common import PayMixin


@tagged("post_install", "-at_install")
class TestPrice(PayMixin, AppointmentCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._set_up_payment()
        cls.paid = cls._pay_type(
            manage_capacity=True, user_capacity=10, price_per="place"
        )

    def test_tax_on_top(self):
        price = self.paid._get_price()
        self.assertEqual((price["total"], price["tax"]), (60.5, 10.5))

    def test_tax_included(self):
        self.tax.price_include_override = "tax_included"
        price = self.paid._get_price()
        self.assertEqual((price["total"], price["tax"]), (50, 8.68))

    def test_what_is_shown_is_what_the_invoice_says(self):
        """Prices that do not come out in cents, for every number of people."""
        for include in ("tax_excluded", "tax_included"):
            for unit in (33.33, 0.07, 19.995, 12.345):
                self.tax.price_include_override = include
                self.product.list_price = unit
                for places in (1, 3, 7):
                    price = self.paid._get_price(places)
                    invoice = self.env["account.move"].create(
                        {
                            "move_type": "out_invoice",
                            "partner_id": self.customer.id,
                            "invoice_line_ids": [
                                Command.create(
                                    {
                                        "product_id": self.product.id,
                                        "quantity": places,
                                        "price_unit": price["values"]["price_unit"],
                                        "tax_ids": price["values"]["tax_ids"],
                                    }
                                )
                            ],
                        }
                    )
                    self.assertFalse(
                        price["currency"].compare_amounts(
                            price["total"], invoice.amount_total
                        ),
                        (include, unit, places),
                    )

    def test_per_appointment(self):
        self.paid.price_per = "booking"
        self.assertEqual(self.paid._get_price(4)["total"], 60.5)

    def test_fiscal_position(self):
        """A customer who pays no tax here sees and pays the price without."""
        none = self.env["account.tax"].create(
            {
                "name": "0% abroad",
                "amount": 0,
                "type_tax_use": "sale",
                "original_tax_ids": [Command.set(self.tax.ids)],
                "country_id": self.tax.country_id.id,
            }
        )
        position = self.env["account.fiscal.position"].create({"name": "Abroad"})
        none.fiscal_position_ids = position
        self.customer.property_account_position_id = position
        self.assertEqual(self.paid._get_price()["total"], 60.5)
        booking = self._online(self.paid)
        self.assertEqual(booking.amount_total, 50)
        self._done(self._transaction(booking))
        self.assertEqual(booking.invoice_id.amount_total, 50)
        self.assertEqual(booking.invoice_id.fiscal_position_id, position)
        self.assertEqual(booking.invoice_id.amount_residual, 0)

    def test_free(self):
        """Nothing to pay is no step to pay."""
        self.product.list_price = 0
        self.assertIsNone(self.paid._get_price())
        self.assertEqual(self._online(self.paid).state, "booked")
        self.product.list_price = 50
        self.paid.has_payment = False
        self.assertIsNone(self.paid._get_price())

    def test_what_a_type_needs(self):
        with self.assertRaisesRegex(ValidationError, "product"):
            self._type(has_payment=True)
        with self.assertRaisesRegex(ValidationError, "company"):
            self.paid.company_id = False
        other = self.env["res.company"].create({"name": "Another"})
        self.product.product_tmpl_id.company_id = other
        with self.assertRaisesRegex(ValidationError, "belongs to another"):
            self._pay_type()

    def test_nothing_to_pay_with(self):
        self.assertFalse(self.paid.no_provider)
        self.provider.is_published = False
        self.paid.invalidate_recordset()
        self.assertTrue(self.paid.no_provider)
        self.assertFalse(self.kind.no_provider)

    def test_price_changes_while_somebody_pays(self):
        booking = self._online(self.paid, places=2)
        transaction = self._transaction(booking)
        self.product.list_price = 80
        self.paid.has_payment = False
        self._done(transaction)
        self.assertEqual(booking.state, "booked")
        self.assertEqual(booking.invoice_id.amount_total, 121)
        self.assertEqual(booking.invoice_id.amount_residual, 0)
