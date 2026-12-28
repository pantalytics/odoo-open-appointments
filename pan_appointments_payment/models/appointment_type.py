# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.fields import Command


class AppointmentType(models.Model):
    _inherit = "pan.appointment.type"

    has_payment = fields.Boolean(
        "Up-front Payment", help="An appointment is booked once it is paid."
    )
    product_id = fields.Many2one(
        "product.product",
        "Product",
        domain="[('type', '=', 'service'), ('sale_ok', '=', True)]",
        ondelete="restrict",
        help="Its sales price and taxes are what the customer pays.",
    )
    price_per = fields.Selection(
        [("booking", "Appointment"), ("place", "Person")],
        "Price per",
        default="booking",
        required=True,
    )
    hold_minutes = fields.Integer(
        "Time to Pay",
        default=15,
        required=True,
        help="How long a time is kept for a customer who is paying.",
    )
    pending_days = fields.Integer(
        "Wait for a Transfer",
        default=3,
        required=True,
        help="How long a time is kept when the money is on its way, as with a bank transfer.",
    )
    no_provider = fields.Boolean(compute="_compute_no_provider")

    _payment_limits = models.Constraint(
        "CHECK(hold_minutes >= 5 AND pending_days >= 0)",
        "Give customers 5 minutes or more to pay.",
    )

    @api.constrains("has_payment", "product_id", "company_id")
    def _check_payment(self):
        if self.env.su and self.env.context.get("pan_appointment_import"):
            return
        for kind in self.filtered("has_payment"):
            product = kind.product_id.sudo()
            if not product:
                raise ValidationError(self.env._("Choose the product to pay for."))
            if not kind.company_id:
                raise ValidationError(
                    self.env._("Choose the company that gets the payment.")
                )
            if (
                product.company_id
                and product.company_id not in kind.company_id.sudo().parent_ids
            ):
                raise ValidationError(
                    self.env._("%s belongs to another company.", product.display_name)
                )

    @api.depends("has_payment", "company_id")
    def _compute_no_provider(self):
        """Nothing to pay with: nobody could book."""
        Provider = self.env["payment.provider"].sudo()
        for kind in self:
            kind.no_provider = kind.has_payment and not Provider.search_count(
                [
                    *Provider._check_company_domain(kind._get_company()),
                    ("state", "!=", "disabled"),
                    ("is_published", "=", True),
                ],
                limit=1,
            )

    def _get_price(self, places=1, partner=None):
        """What an appointment costs this customer, the way an invoice counts it. None when it is free."""
        self.ensure_one()
        company = self.sudo()._get_company()
        kind = self.sudo().with_company(company)
        product = kind.product_id
        if not kind.has_payment or not product:
            return None
        position = kind.env["account.fiscal.position"]._get_fiscal_position(
            partner or kind.env["res.partner"]
        )
        currency = company.currency_id
        price_unit = product._get_tax_included_unit_price(
            company,
            currency,
            fields.Date.context_today(kind),
            "sale",
            fiscal_position=position,
        )
        taxes = position.map_tax(product.taxes_id._filter_taxes_by_company(company))
        quantity = places if kind.price_per == "place" else 1
        total, tax = kind._count_price(
            company, currency, partner, product, price_unit, taxes, quantity
        )
        if currency.compare_amounts(total, 0) <= 0:
            return None
        return {
            "total": total,
            "tax": tax,
            "currency": currency,
            "values": {
                "product_id": product.id,
                "quantity": quantity,
                "price_unit": price_unit,
                "tax_ids": [Command.set(taxes.ids)],
                "fiscal_position_id": position.id,
                "currency_id": currency.id,
                "amount_total": total,
                "amount_tax": tax,
            },
        }

    def _count_price(
        self, company, currency, partner, product, price_unit, taxes, quantity
    ):
        """``(total, tax)`` to the cent, the way an invoice counts them."""
        Tax = self.env["account.tax"]
        line = Tax._prepare_base_line_for_taxes_computation(
            {},
            product_id=product,
            partner_id=partner or self.env["res.partner"],
            currency_id=currency,
            tax_ids=taxes,
            price_unit=price_unit,
            quantity=quantity,
            rate=1.0,
        )
        Tax._add_tax_details_in_base_lines([line], company)
        Tax._round_base_lines_tax_details([line], company)
        totals = Tax._get_tax_totals_summary([line], currency, company)
        return (
            currency.round(totals["total_amount_currency"]),
            currency.round(totals["tax_amount_currency"]),
        )

    def _get_shown_price(self, places=1):
        """For who looks at the page. Of a visitor we know nothing yet."""
        user = self.env.user
        return self._get_price(places, None if user._is_public() else user.partner_id)
