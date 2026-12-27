# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields, models
from odoo.addons.pan_appointments.models.booking_places import SlotTaken
from odoo.exceptions import UserError
from odoo.fields import Command

from .booking import WAITING

MAX_TRIES = 10


class AppointmentBooking(models.Model):
    """From the first try to pay to the invoice. The time is only promised by ``_check_free``."""

    _inherit = "pan.appointment.booking"

    def _lock_payment(self):
        """Two payments of one booking are handled one after the other."""
        self.env["pan.appointment.lock"].sudo()._take([f"booking-{self.id}"])

    def _as_customer(self):
        """In a cron or a webhook the same as on the page."""
        company = self.sudo().company_id
        return (
            self.sudo()
            .with_context(
                allowed_company_ids=company.ids,
                pan_online=True,
                pan_appointment_import=False,
            )
            .with_company(company)
        )

    # Before

    def _find_own_time(self):
        """SlotTaken when a customer could not choose this time any more."""
        self.ensure_one()
        who = self.user_id or self.line_ids.resource_id
        _stop, ids = self._find_free(self.type_id, self.start, who, self.places, self)
        if not set(ids) & set(who.ids):
            raise SlotTaken(self.env._("This time is not free any more."))

    def _can_be_paid(self):
        """Whether it makes sense to show how. Reads only."""
        if self._is_kept():
            return True
        try:
            self._find_own_time()
        except SlotTaken:
            return False
        return True

    def _start_payment(self):
        """Keep the time for who starts to pay, or say why that is no use."""
        self.ensure_one()
        self._lock_payment()
        transactions = self.transaction_ids
        if not self._is_to_pay() or any(
            t.state in ("authorized", "done") for t in transactions
        ):
            raise UserError(self.env._("This appointment is paid or cancelled."))
        if len(transactions) >= MAX_TRIES:
            raise UserError(self.env._("Too many tries. Contact us to pay."))
        until = self._get_pay_until(self.type_id)
        if self._is_kept():
            self.pay_until = max(self.pay_until, until)
            return
        self._find_own_time()
        self._keep_until(until)

    def _keep_until(self, until):
        self.write({"state": "unpaid", "pay_until": until})
        self._check_free()

    def _payment_changed(self, state):
        """The news of the provider, before Odoo handles the payment: until then nobody else gets the time."""
        for booking in self.sudo():
            if not booking._is_kept():
                continue
            now = fields.Datetime.now()
            if state in ("cancel", "error"):
                if not booking.is_waiting:
                    booking.pay_until = min(
                        booking.pay_until, booking._get_pay_until(booking.type_id)
                    )
                continue
            days = 4 if state == "done" else booking.type_id.pending_days
            booking.pay_until = max(booking.pay_until, now + timedelta(days=days))

    # After

    def _payment_pending(self, transaction):
        """On its way. The customer gets how to pay by mail: the page may be closed."""
        self.ensure_one()
        self._lock_payment()
        if not self._is_to_pay():
            return
        if not self._is_kept():
            days = timedelta(days=self.type_id.pending_days)
            try:
                with self.env.cr.savepoint():
                    self._find_own_time()
                    self._keep_until(fields.Datetime.now() + days)
            except UserError:
                # The page says so. What comes in anyway is given back
                return
        others = self.transaction_ids - transaction
        if transaction.state == "pending" and not any(
            t.state in WAITING for t in others
        ):
            self._mail_customers("to_pay", self.partner_id)

    def _payment_done(self, transaction):
        """Booked, or somebody has to give the money back. Raises nothing a retry does not solve."""
        self.ensure_one()
        self._lock_payment()
        amount = transaction.currency_id.format(transaction.amount)
        if self.invoice_id:
            self._refund(self.env._("Paid twice"), amount)
            return
        if self._is_to_pay():
            try:
                with self.env.cr.savepoint():
                    self._book_paid()
            except UserError:
                _ = self.with_context(lang=self._get_lang()).env._
                self.write(
                    {
                        "state": "cancelled",
                        "cancel_reason": _(
                            "This time was taken before your payment came in."
                        ),
                    }
                )
        if self.state == "cancelled":
            self._refund(self.env._("Paid too late"), amount)
            return
        try:
            with self.env.cr.savepoint():
                self._make_invoice(transaction)
        except UserError as error:
            self._tell_office(
                self.env._("Paid, without an invoice"), f"{amount}. {error}"
            )
            return
        self._mail_customers("paid", self.partner_id)

    def _book_paid(self):
        if not self._is_kept() and (
            self.start <= fields.Datetime.now() or any(self._get_warnings())
        ):
            raise SlotTaken(self.env._("This time is not free any more."))
        self.write({"state": self.paid_state or "booked", "pay_until": False})

    def _refund(self, summary, amount):
        self._tell_office(summary, self.env._("Give %s back to the customer.", amount))
        self._mail_customers("refund", self.partner_id)

    def _make_invoice(self, transaction):
        """Posted here and reconciled by Odoo, which does that with every invoice of a payment."""
        # A payment term of the customer means nothing: it is paid
        invoice = self.env["account.move"].create(
            {
                "move_type": "out_invoice",
                "company_id": self.company_id.id,
                "partner_id": self.partner_id.id,
                "currency_id": self.currency_id.id,
                "fiscal_position_id": self.fiscal_position_id.id,
                "invoice_date": fields.Date.context_today(self),
                "invoice_payment_term_id": False,
                "invoice_origin": transaction.reference,
                "invoice_line_ids": [
                    Command.create(
                        {
                            "product_id": self.product_id.id,
                            "name": f"{self.with_context(lang=self._get_lang()).type_id.name}\n{self.when}",
                            "quantity": self.quantity,
                            "price_unit": self.price_unit,
                            "tax_ids": [Command.set(self.tax_ids.ids)],
                        }
                    )
                ],
            }
        )
        invoice.action_post()
        self.invoice_id = invoice
        transaction.invoice_ids = [Command.set(invoice.ids)]

    def _get_refund_due(self):
        """What the customer paid for nothing: too late, or twice."""
        self.ensure_one()
        booking = self.sudo()
        return max(
            booking.amount_paid - (booking.amount_total if booking.invoice_id else 0), 0
        )

    def _get_invoice_url(self):
        """With the token of the invoice: only for who the contact is."""
        invoice = self.sudo().invoice_id
        return invoice and f"{self.get_base_url()}{invoice.get_portal_url()}"
