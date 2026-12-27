# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models
from odoo.addons.pan_appointments.models.booking import RAW
from odoo.exceptions import UserError
from odoo.fields import Command


class MailActivity(models.Model):
    _inherit = "mail.activity"

    # Which news of a payment it is about, to take it away once that is over
    pan_payment = fields.Char("Payment News", readonly=True, copy=False)


class AppointmentBooking(models.Model):
    """What the office does to an appointment with a payment, and what it still has to do."""

    _inherit = "pan.appointment.booking"

    def _drop_activities(self, *news):
        self.sudo().activity_ids.filtered(lambda a: a.pan_payment in news).unlink()

    def _follow_reserved(self):
        """Money that is only reserved: somebody takes it, or lets it go when there is nothing to pay for."""
        for booking in self._as_customer():
            reserved = booking.transaction_ids.filtered(
                lambda t: t.state == "authorized"
            )
            news = reserved and "capture"
            if reserved and (booking.state == "cancelled" or booking.is_paid):
                news = "void"
            told = booking.activity_ids.filtered(
                lambda a: a.pan_payment in ("capture", "void")
            )
            if news and news in told.mapped("pan_payment"):
                continue
            told.unlink()
            if news:
                amounts = reserved.mapped("amount")
                booking._tell_office(
                    news, sum(amounts) if news == "void" else amounts[-1]
                )

    def _pay_with_received(self):
        """Open again after money came in too late: it is paid with that. What was given back does not count."""
        booking = self._as_customer()
        booking._lock_payment()
        if booking.is_paid:
            booking._drop_activities("cancelled")
            return
        # One that is not handled yet does all this by itself
        received = booking.transaction_ids.filtered(
            lambda t: (
                t.state == "done"
                and t.is_post_processed
                and t.currency_id.compare_amounts(t._pan_get_kept(), 0) > 0
            )
        ).sorted("id")
        if received:
            booking._drop_activities("late")
            booking._set_paid(received[0], sum(t._pan_get_kept() for t in received))

    # Another number of people

    def _get_repriced(self, vals):
        """The bookings that cost something else with this number of people. Refused once money is on its way."""
        places = vals.get("places")
        if not places or self._is_importing() or self.env.context.get("pan_raw") is RAW:
            return self.browse()
        found = self.sudo().filtered(
            lambda b: (
                b.amount_total
                and b.places != places
                # Priced per person when it was booked, whatever the type says now
                and b.quantity == b.places
                and (b.places > 1 or b.type_id.price_per == "place")
            )
        )
        for booking in found:
            booking._lock_payment()
            if booking.is_paid or booking.is_waiting:
                raise UserError(
                    self.env._(
                        "A payment for %s people came in or is on its way. Make another appointment for who comes extra.",
                        booking.places,
                    )
                )
        return found

    def _reprice(self):
        """The price per person stays what the customer saw."""
        for booking in self._as_customer():
            total, tax = booking.type_id._count_price(
                booking.company_id,
                booking.currency_id,
                booking.partner_id,
                booking.product_id,
                booking.price_unit,
                booking.tax_ids,
                booking.places,
            )
            booking.with_context(pan_raw=RAW).write(
                {
                    "quantity": booking.places,
                    "amount_total": total,
                    "amount_tax": tax,
                }
            )

    # The module goes

    def _leave_payment(self, transaction):
        """Nobody follows this payment any more. On the customer, as the appointments may go as well."""
        booking = self._as_customer()
        booking._drop_activities("capture", "void")
        news = "reserved" if transaction.state == "authorized" else "coming"
        about = f"{booking.display_name}, {booking.when}. {transaction.reference}"
        booking._tell_office(news, transaction.amount, about, booking.partner_id)

    def _move_activities(self):
        """To the customer: somebody still has to give the money back."""
        partner_model = self.env["ir.model"]._get_id("res.partner")
        for booking in self.sudo():
            for activity in booking.activity_ids.filtered("pan_payment"):
                about = f"{booking.display_name}, {booking.when}"
                activity.write(
                    {
                        "res_model_id": partner_model,
                        "res_id": booking.partner_id.id,
                        "summary": f"{activity.summary}: {about}",
                    }
                )


class AppointmentType(models.Model):
    _inherit = "pan.appointment.type"

    def _close_paid(self):
        """Without the payment they would be free: not on the page, and not by a link."""
        kinds = self.with_context(active_test=False).search(
            [("has_payment", "=", True)]
        )
        kinds.is_published = False
        links = self.env["pan.appointment.invite"].search(
            [("type_ids", "in", kinds.ids)]
        )
        for link in links:
            if link.type_ids - kinds:
                link.type_ids = [Command.unlink(k.id) for k in link.type_ids & kinds]
            else:
                link.active = False
