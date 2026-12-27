# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models
from odoo.exceptions import UserError


class PaymentTransaction(models.Model):
    _inherit = "payment.transaction"

    pan_booking_id = fields.Many2one(
        "pan.appointment.booking",
        "Appointment",
        readonly=True,
        copy=False,
        index="btree_not_null",
        ondelete="set null",
    )

    def _update_state(self, allowed_states, target_state, state_message):
        """The return page and the webhook both come through here, in any order; the second changes nothing."""
        changed = super()._update_state(allowed_states, target_state, state_message)
        ours = changed.filtered("pan_booking_id")
        if ours:
            ours.pan_booking_id._payment_changed(target_state)
            if target_state == "done":
                # Not every ten minutes: the customer may have closed the browser
                self.env.ref("payment.cron_post_process_payment_tx").sudo()._trigger()
        return changed

    def _post_process(self):
        """The booking first, so that Odoo finds the invoice to reconcile the payment with."""
        ours = self.filtered("pan_booking_id")
        super(PaymentTransaction, self - ours)._post_process()
        for transaction in ours:
            booking = transaction.pan_booking_id._as_customer()
            if transaction.state in ("pending", "authorized"):
                booking._payment_pending(transaction)
            elif transaction.state == "done" and not transaction.payment_id:
                booking._payment_done(transaction)
            try:
                with self.env.cr.savepoint():
                    super(PaymentTransaction, transaction)._post_process()
            except UserError as error:
                # Of the books only, a closed month for one. The appointment is not lost over it
                transaction.is_post_processed = True
                booking._tell_office(
                    booking.env._("Paid, not in the books"),
                    f"{transaction.reference}. {error}",
                )
