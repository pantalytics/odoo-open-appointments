# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.pan_appointments.models.booking import HOLDING, RAW
from odoo.addons.pan_appointments.tools import to_local
from odoo.exceptions import AccessError, UserError
from odoo.fields import Domain
from odoo.tools import format_datetime, format_time

# On its way, or here and not handled yet
WAITING = ("pending", "authorized", "done")
# Filled in by the payment only: with them somebody would book for free, or at another price
INNER = {
    "pay_until", "paid_state", "product_id", "quantity", "price_unit", "tax_ids",
    "fiscal_position_id", "currency_id", "amount_total", "amount_tax", "invoice_id",
    "transaction_ids", "is_paid",
}  # fmt: skip


class AppointmentBooking(models.Model):
    """A booking that is not paid yet: it keeps its time for a while, and nobody is told."""

    _inherit = "pan.appointment.booking"

    state = fields.Selection(
        selection_add=[("unpaid", "To Pay"), ("request",)],
        ondelete={
            "unpaid": lambda bookings: bookings.with_context(pan_raw=RAW).write(
                {"state": "cancelled"}
            )
        },
    )
    # Kept after a time that ran out, empty after a cancellation: only the first can still be paid
    pay_until = fields.Datetime("Wait for Payment Until", readonly=True, copy=False)
    kept_until = fields.Datetime(compute="_compute_kept_until")
    paid_state = fields.Char(readonly=True, copy=False)

    # The price when the customer started to pay: a new one is not for them
    product_id = fields.Many2one(
        "product.product", readonly=True, copy=False, ondelete="set null"
    )
    quantity = fields.Integer(readonly=True, copy=False)
    price_unit = fields.Float(readonly=True, copy=False)
    tax_ids = fields.Many2many(
        "account.tax",
        "pan_appointment_booking_tax_rel",
        string="Taxes",
        readonly=True,
        copy=False,
    )
    fiscal_position_id = fields.Many2one(
        "account.fiscal.position", readonly=True, copy=False
    )
    currency_id = fields.Many2one("res.currency", readonly=True, copy=False)
    amount_total = fields.Monetary("Price", readonly=True, copy=False)
    amount_tax = fields.Monetary("Tax", readonly=True, copy=False)

    invoice_id = fields.Many2one(
        "account.move", "Invoice", readonly=True, copy=False, index="btree_not_null",
        groups="account.group_account_readonly,account.group_account_invoice",
    )  # fmt: skip
    transaction_ids = fields.One2many(
        "payment.transaction", "pan_booking_id", "Payments", readonly=True, copy=False,
        groups="account.group_account_invoice",
    )  # fmt: skip
    # A payment was taken for this appointment, also when the books refused the invoice. Every next one goes back
    is_paid = fields.Boolean(readonly=True, copy=False)
    amount_paid = fields.Monetary(
        "Paid", compute="_compute_amount_paid", compute_sudo=True
    )
    is_waiting = fields.Boolean(compute="_compute_amount_paid", compute_sudo=True)
    is_pending = fields.Boolean(compute="_compute_amount_paid", compute_sudo=True)

    @api.depends("pay_until", "start")
    def _compute_kept_until(self):
        """Never longer than the start: what is over is not paid for any more."""
        for booking in self:
            until = booking.pay_until
            booking.kept_until = until and min(until, booking.start or until)

    @api.depends(
        "transaction_ids.state",
        "transaction_ids.amount",
        "transaction_ids.child_transaction_ids.state",
        "transaction_ids.child_transaction_ids.child_transaction_ids.state",
    )
    def _compute_amount_paid(self):
        """What the customer paid online, without what they got back."""
        for booking in self:
            transactions = booking.transaction_ids
            # A payment that was captured by hand is given back one level deeper
            children = transactions.child_transaction_ids
            children |= children.child_transaction_ids
            done = (transactions | children).filtered(
                lambda t: (
                    t.state == "done"
                    # A payment in parts is counted by its parts
                    and not t.child_transaction_ids.filtered(
                        lambda c: c.operation == t.operation and c.state == "done"
                    )
                )
            )
            booking.amount_paid = sum(done.mapped("amount"))
            booking.is_waiting = any(t.state in WAITING for t in transactions)
            booking.is_pending = any(t.state == "pending" for t in transactions)

    # Nobody writes it over RPC

    def _check_inner(self, vals_list):
        if self.env.su:
            return
        if any(INNER & v.keys() or v.get("state") == "unpaid" for v in vals_list):
            raise AccessError(self.env._("Only a payment changes this."))

    def _without_inner_defaults(self):
        self = super()._without_inner_defaults()
        if self.env.su:
            return self
        context = {
            k: v
            for k, v in self.env.context.items()
            if k.removeprefix("default_") not in INNER
        }
        if context.get("default_state") == "unpaid":
            del context["default_state"]
        return self.with_context(context)

    @api.model_create_multi
    def create(self, vals_list):
        self._check_inner(vals_list)
        return super().create(vals_list)

    def write(self, vals):
        self._check_inner([vals])
        if vals.get("state") == "cancelled" and "pay_until" not in vals:
            # Cancelled is not the same as too late
            open_ones = self.sudo().filtered("pay_until")
            if open_ones:
                open_ones.with_context(pan_raw=RAW).write({"pay_until": False})
        repriced = self._get_repriced(vals)
        result = super().write(vals)
        repriced._reprice()
        return result

    @api.ondelete(at_uninstall=False)
    def _unlink_except_paying(self):
        """The money would come in for nothing."""
        since = fields.Datetime.now() - timedelta(days=30)
        if any(
            t.state in ("pending", "authorized")
            or (t.state == "draft" and t.last_state_change > since)
            or (t.state == "done" and not t.is_post_processed)
            for t in self.sudo().transaction_ids
        ):
            raise UserError(self.env._("A customer may still pay for this."))

    # The time is kept

    def _get_holding_domain(self, states=HOLDING):
        now = fields.Datetime.now()
        return super()._get_holding_domain(states) | (
            Domain("state", "=", "unpaid")
            & Domain("pay_until", ">", now)
            & Domain("start", ">", now)
        )

    def _holds_time(self):
        return super()._holds_time() or self._is_kept()

    def _sync_event(self, before=None):
        """Not in anybody's calendar before it is paid."""
        return super(
            AppointmentBooking, self.filtered(lambda b: b.state != "unpaid")
        )._sync_event(before)

    def _get_online_values(self, kind, start, stop, places, values):
        values = super()._get_online_values(kind, start, stop, places, values)
        partner = self.env["res.partner"].browse(values.get("partner_id"))
        price = kind._get_price(places, partner)
        if not price:
            return values
        return {
            **values,
            **price["values"],
            "paid_state": values["state"],
            "state": "unpaid",
            "pay_until": self._get_pay_until(kind),
        }

    def _get_pay_until(self, kind):
        return fields.Datetime.now() + timedelta(minutes=kind.hold_minutes)

    def _is_to_pay(self):
        """Not paid yet and not cancelled. The time may have been given to somebody else since."""
        self.ensure_one()
        return self.state == "unpaid" or (
            self.state == "cancelled" and bool(self.pay_until)
        )

    def _is_kept(self):
        now = fields.Datetime.now()
        return self.state == "unpaid" and (self.kept_until or now) > now

    def _format_kept_until(self, lang):
        """With the day, unless that is today for the customer."""
        self.ensure_one()
        env = self.env(context={**self.env.context, "lang": lang})
        until = self.kept_until
        time = format_time(env, until, tz=self.tz, time_format="short")
        today = to_local(fields.Datetime.now(), self.tz).date()
        if to_local(until, self.tz).date() == today:
            return time
        day = format_datetime(env, until, tz=self.tz, dt_format="EEEE d MMMM")
        return f"{day}, {time}"

    def _cron_release_unpaid(self):
        """The time is free already by then. This is for who looks at the list."""
        now = fields.Datetime.now()
        late = self.search(
            Domain("state", "=", "unpaid")
            & (Domain("pay_until", "<=", now) | Domain("start", "<=", now))
        )
        for booking in late:
            if any(
                # Reserved money is not late: the office decides, and has an activity for it
                t.state == "authorized"
                or (t.state == "done" and not t.is_post_processed)
                for t in booking.transaction_ids
            ):
                continue
            vals = {"state": "cancelled", "pay_until": booking.pay_until}
            if booking.is_waiting:
                _ = booking.with_context(lang=booking._get_lang()).env._
                vals["cancel_reason"] = _("Your payment did not come in on time.")
            booking.write(vals)

    # Who is told

    def _tell_change(self, before):
        if before["state"] != self.state:
            self._follow_reserved()
        if before["state"] == "unpaid" and self.state == "cancelled":
            # Only who was told how to pay has heard of it
            if self.sudo().is_waiting:
                self.sudo()._mail_customers("cancelled", self.partner_id)
            return
        if before["state"] == self.state == "unpaid":
            self._tell_waiting(before)
            return
        super()._tell_change(before)
        if self.state == "cancelled" and before["state"] != "cancelled":
            # By whatever door: the page, the form, the calendar
            self._tell_paid_and_cancelled()
        elif before["state"] == "cancelled" and self.state not in (
            "cancelled",
            "unpaid",
        ):
            self._pay_with_received()

    def _tell_waiting(self, before):
        """Changed while the money is on its way."""
        booking = self.sudo()
        if not booking.is_waiting:
            return
        customer = self._get_customer_key(self.partner_id, self.email)
        if before["customer"] != customer:
            # The link they had stopped, or somebody else pays
            booking._mail_customers("to_pay", self.partner_id)
        elif before["moment"] != (self.start, self.stop):
            booking._mail_customers("moved", self.partner_id)

    def _tell_paid_and_cancelled(self):
        booking = self.sudo()
        # What was paid twice has an activity already
        amount = booking.amount_paid - booking._get_refund_due()
        if booking.is_paid and booking.currency_id.compare_amounts(amount, 0) > 0:
            booking._tell_office("cancelled", amount)

    def _get_template(self, news):
        if news in ("to_pay", "paid", "refund"):
            return self.env.ref(
                f"pan_appointments_payment.mail_{news}", raise_if_not_found=False
            )
        return super()._get_template(news)

    def _tell_office(self, news, amount, reason="", on=None):
        """Something a person has to do, in their language. Never an error: the money is here already."""
        self.ensure_one()
        managers = self.env.ref("pan_appointments.group_manager").all_user_ids
        candidates = self.type_id.user_id | self.user_id | managers.sorted("id")
        user = candidates.filtered(lambda u: u.active and self._is_seen_by(u))[:1]
        booking = self.with_context(lang=user.lang or self.company_id.partner_id.lang)
        _ = booking.env._
        amount = self.currency_id.format(amount)
        back = _("Give %s back to the customer.", amount)
        summary, note = {
            "late": (_("Paid too late"), back),
            "twice": (_("Paid twice"), back),
            "more": (_("Paid too much"), back),
            "capture": (
                _("Capture the payment"),
                _("%s is reserved, not received.", amount),
            ),
            "void": (
                _("Void the payment"),
                _("%s is reserved and no longer needed.", amount),
            ),
            "reserved": (_("Capture or void the payment"), f"{amount}. {reason}"),
            "coming": (_("Payment on its way"), f"{amount}. {reason}"),
            "cancelled": (
                _("Cancelled, was paid"),
                _("%s was paid. Decide about a refund.", amount),
            ),
            "no_invoice": (_("Paid, without an invoice"), f"{amount}. {reason}"),
            "no_payment": (_("Paid, not in the books"), f"{amount}. {reason}"),
        }[news]
        place = (on or booking).with_env(booking.env)
        if not user:
            place.message_post(body=f"{summary}. {note}")
            return
        place.activity_schedule(
            "mail.mail_activity_data_todo",
            user_id=user.id,
            summary=summary,
            note=note,
            pan_payment=news,
        )

    # Buttons

    def _cancel(self, reason=False):
        self.filtered(lambda b: b.state == "unpaid").write(
            {"state": "cancelled", "cancel_reason": reason}
        )
        return super()._cancel(reason)

    def action_book_unpaid(self):
        """The customer pays in another way."""
        for booking in self._check_handle().filtered(lambda b: b.state == "unpaid"):
            booking.write({"state": booking.paid_state or "booked", "pay_until": False})

    def action_payment_received(self):
        """The money of a bank transfer is on the account."""
        self.ensure_one()
        self.check_access("read")
        if not self.env.user.has_group("account.group_account_invoice"):
            raise AccessError(self.env._("This is for who does the invoices."))
        waiting = self.sudo().transaction_ids.filtered(lambda t: t.state == "pending")
        if waiting:
            waiting[-1:]._set_done()
            waiting[-1:]._post_process()

    def action_open_invoice(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "account.move",
            "res_id": self.invoice_id.id,
            "view_mode": "form",
        }

    def action_open_payments(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Payments"),
            "res_model": "payment.transaction",
            "view_mode": "list,form",
            "domain": [("pan_booking_id", "=", self.id)],
            "context": {"create": False},
        }
