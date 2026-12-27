# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from unittest.mock import patch

from odoo.fields import Command


class PayMixin:
    """A product of 50 without 21% tax, and a provider that calls nobody."""

    @classmethod
    def _set_up_payment(cls, company=None):
        company = company or cls.env.company
        env = cls.env(context={**cls.env.context, "allowed_company_ids": company.ids})
        if not company.chart_template:
            env["account.chart.template"].try_loading(
                "generic_coa", company, install_demo=False
            )
        cls.env["payment.provider"].search(
            [("company_id", "=", company.id)]
        ).is_published = False
        cls.tax = env["account.tax"].create(
            {"name": "21% test", "amount": 21, "type_tax_use": "sale",
             "price_include_override": "tax_excluded", "country_id": company.account_fiscal_country_id.id}
        )  # fmt: skip
        cls.product = env["product.product"].create(
            {"name": "Advice, one hour", "type": "service", "list_price": 50,
             "taxes_id": [Command.set(cls.tax.ids)]}
        )  # fmt: skip
        cls.method = env.ref("payment.payment_method_unknown")
        cls.provider = env["payment.provider"].create(
            {"name": "Test", "code": "none", "state": "test", "is_published": True, "company_id": company.id,
             "payment_method_ids": [Command.set(cls.method.ids)]}
        )  # fmt: skip
        cls.method.active = True
        Method = type(env["account.payment.method"])
        known = Method._get_payment_method_information
        with patch.object(
            Method,
            "_get_payment_method_information",
            lambda self: {
                **known(self),
                "none": {"mode": "electronic", "type": ("bank",)},
            },
        ):
            if not env["account.payment.method"].search([("code", "=", "none")]):
                env["account.payment.method"].create(
                    {"name": "Test", "code": "none", "payment_type": "inbound"}
                )
            cls.provider.journal_id = env["account.journal"].search(
                [("type", "=", "bank"), ("company_id", "=", company.id)], limit=1
            )

    @classmethod
    def _pay_type(cls, **vals):
        return cls._type(has_payment=True, product_id=cls.product.id, **vals)

    def _transaction(self, booking, **vals):
        """What the page makes once the customer presses Pay."""
        booking = booking.sudo()
        booking._start_payment()
        return self.env["payment.transaction"].create(
            {
                "provider_id": self.provider.id,
                "payment_method_id": self.method.id,
                "reference": f"APT{booking.id}-{len(booking.transaction_ids)}",
                "amount": booking.amount_total,
                "currency_id": booking.currency_id.id,
                "partner_id": booking.partner_id.id,
                "operation": "online_direct",
                "pan_booking_id": booking.id,
                **vals,
            }
        )

    def _done(self, transaction):
        """The provider says so, and Odoo handles it."""
        transaction._set_done()
        transaction._post_process()

    def _activities(self, booking):
        return booking.sudo().activity_ids.mapped("summary")
