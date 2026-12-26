# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import secrets

from odoo import fields, models

from .booking import HOLDING, OPEN, RAW


class AppointmentBooking(models.Model):
    """What follows from a change: the check, the meeting, the reminders and the news."""

    _inherit = "pan.appointment.booking"

    def _get_snapshot(self):
        self.ensure_one()
        return {
            "moment": (self.start, self.stop),
            "state": self.state,
            "person": self.user_id,
            "customer": self.partner_id,
            "partners": self.sudo()._get_event_partners(),
            "takes": self._get_takes(),
        }

    def _get_takes(self):
        """Everything it takes from somebody else: when this stays the same, nothing has to be free."""
        lines = self.sudo().line_ids
        return (
            self.start,
            self.stop,
            self.user_id,
            self.places,
            {(line.resource_id.id, line.capacity_used) for line in lines},
        )

    def _complete_contact(self):
        """What a colleague typed on the phone, on a contact that has none: the mail goes there."""
        self.ensure_one()
        if self.env.context.get("pan_online"):
            return
        partner = self.sudo().partner_id
        missing = {
            field: self[field]
            for field in ("email", "phone")
            if self[field] and not partner[field]
        }
        if missing:
            partner.write(missing)

    def _after_change(self, before, vals):
        self.ensure_one()
        self._complete_contact()
        if "places" in vals and self.line_ids and "resource_ids" not in vals:
            self._set_lines(self.line_ids.resource_id)
        if "resource_ids" in vals or "user_id" in vals:
            # Emptied by hand: it still happens somewhere
            self.with_context(pan_raw=RAW)._complete()
        if self.state in HOLDING and (
            before["state"] not in HOLDING or before["takes"] != self._get_takes()
        ):
            self._check_free()
        self._sync_event(before["partners"])
        self._schedule_reminders()
        self._tell_change(before)

    def _is_other_customer(self, partner):
        """Two contacts with one address are the same customer."""
        self.ensure_one()
        old = self.partner_id
        return old != partner and (
            not old.email_normalized or old.email_normalized != partner.email_normalized
        )

    def _tell_old_customer(self, vals):
        """Somebody else gets the appointment: it is over for who had it, and so is their link."""
        self.ensure_one()
        partner = self.env["res.partner"].browse(vals.get("partner_id") or [])
        if not partner or not self._is_other_customer(partner):
            return
        booking = self.sudo()
        if self.state in OPEN and self.stop > fields.Datetime.now():
            booking.with_context(pan_was_booked=self.state == "booked")._mail_customers(
                "cancelled", self.partner_id, with_link=False
            )
        booking.with_context(pan_raw=RAW).token = secrets.token_urlsafe(24)

    def _tell_change(self, before):
        """One mail for one change: what is over, and coming or not coming, is no news for the customer."""
        self.ensure_one()
        if self.stop <= fields.Datetime.now():
            return
        state, moved = before["state"], before["moment"] != (self.start, self.stop)
        if before["person"] != self.user_id and state in OPEN:
            self._tell_other_person(before["person"], moved)
        # Somebody who was not the customer before has not heard of it
        new = self.partner_id.browse()
        if (
            state in OPEN
            and self.partner_id.email_normalized != before["customer"].email_normalized
        ):
            new = self.partner_id
            if self.state in OPEN:
                self.sudo()._mail_customers(self.state, new)
        if self.state == "cancelled" != state:
            self.with_context(pan_was_booked=state == "booked")._tell("cancelled", new)
        elif self.state == "booked" and state in ("request", "cancelled"):
            self._tell("booked", new)
        elif self.state == "request" and state != "request" and not moved:
            self._tell("request", new)
        elif moved and self.state in OPEN:
            self._tell("moved", new)
