# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError

from .booking import OPEN, RAW


class CalendarAlarm(models.Model):
    _inherit = "calendar.alarm"

    pan_default_reminder = fields.Boolean("On New Appointment Types")


class CalendarEvent(models.Model):
    _inherit = "calendar.event"

    pan_booking_ids = fields.One2many(
        "pan.appointment.booking", "event_id", "Appointment", copy=False
    )
    pan_is_booking = fields.Boolean(
        string="Is Appointment", compute="_compute_pan_is_booking", compute_sudo=True
    )

    @api.depends("pan_booking_ids")
    def _compute_pan_is_booking(self):
        for event in self:
            event.pan_is_booking = bool(event.pan_booking_ids)

    @api.model
    def _get_public_fields(self):
        return super()._get_public_fields() | {"pan_booking_ids", "pan_is_booking"}

    def write(self, vals):
        if self.env.context.get("pan_from_booking") is RAW:
            return super().write(vals)
        watched = {
            "start", "stop", "duration", "start_date", "stop_date", "allday", "active",
        } & vals.keys()  # fmt: skip
        bookings = (
            self.sudo().pan_booking_ids
            if watched or vals.get("recurrency") or "alarm_ids" in vals
            else self.env["pan.appointment.booking"]
        )
        # What happened in Google or Outlook is taken as it is: an error would stop their whole synchronization
        outside = self._pan_is_outside()
        if watched and not outside and not self.env.su:
            bookings._check_meeting()
        if bookings and vals.get("recurrency") and not outside:
            raise UserError(self.env._("An appointment with a customer cannot repeat."))
        if bookings and vals.get("allday") and not outside:
            raise UserError(
                self.env._(
                    "An appointment with a customer has a start and an end time."
                )
            )
        reminders = {event: event.alarm_ids for event in bookings.event_id}
        result = super().write(vals)
        if not outside:
            # Before a move, which writes them on the meeting again
            changed = bookings.filtered(
                lambda b: (
                    b.state == "booked"
                    and b.event_id.alarm_ids != reminders[b.event_id]
                )
            )
            changed.sudo(self.env.su)._take_reminders()
        if bookings:
            if vals.get("active") is False:
                bookings._event_gone()
            elif watched - {"active"}:
                bookings._event_moved(outside)
        return result

    def unlink(self):
        bookings = self.env["pan.appointment.booking"]
        if self.env.context.get("pan_from_booking") is not RAW:
            bookings = self.sudo().pan_booking_ids
            if not self.env.su and not self._pan_is_outside():
                bookings._check_meeting()
        result = super().unlink()
        bookings.exists()._event_gone()
        return result

    def _pan_is_outside(self):
        """Whether the synchronization writes this. It does so as superuser: the context and the id of the other
        calendar can be sent by anybody."""
        return (
            self.env.su
            and self.env.context.get("dont_notify")
            and all(event._pan_is_linked() for event in self)
        )

    def _pan_is_linked(self):
        """Whether it is in a Google or Outlook calendar as well."""
        return any(self[f] for f in ("google_id", "microsoft_id") if f in self._fields)

    def action_unlink_event(self, attendee_id=None, recurrence=False):
        """Odoo asks what mail to send. The customer of an appointment gets ours, with a reason."""
        bookings = self.sudo().pan_booking_ids
        coming = bookings.filtered(
            lambda b: b.state in OPEN and b.stop > fields.Datetime.now()
        )
        if coming:
            return coming.sudo(False).action_cancel()
        if bookings:
            self.unlink()
            return {
                "type": "ir.actions.act_url",
                "target": "self",
                "url": "/odoo/calendar",
            }
        return super().action_unlink_event(attendee_id, recurrence)

    def action_pan_booking(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "res_model": "pan.appointment.booking",
            "res_id": self.pan_booking_ids[:1].id,
            "view_mode": "form",
        }


class CalendarAttendee(models.Model):
    _inherit = "calendar.attendee"

    def _notify_attendees(self, mail_template, notify_author=False, force_send=False):
        """Who is in a booking is told by the booking, and not by Odoo about its meeting as well."""
        told = self.filtered(lambda a: a._pan_is_told())
        return super(CalendarAttendee, self - told)._notify_attendees(
            mail_template, notify_author=notify_author, force_send=force_send
        )

    def _pan_is_told(self):
        self.ensure_one()
        booking = self.sudo().event_id.pan_booking_ids[:1]
        person = booking.user_id.partner_id
        if self.partner_id == person:
            # Their reminder is Odoo's
            return bool(booking) and not self.env.context.get("pan_reminder")
        return self.partner_id in booking.partner_id | booking.guest_ids


class CalendarAlarmManager(models.AbstractModel):
    _inherit = "calendar.alarm_manager"

    @api.model
    def _send_reminder(self):
        """The customers first, by ourselves: Odoo sends nothing for a meeting that Google or Outlook has too."""
        self.env["pan.appointment.booking"].sudo()._remind_customers()
        return super(
            CalendarAlarmManager, self.with_context(pan_reminder=True)
        )._send_reminder()

    def _get_events_by_alarm_to_notify(self, alarm_type):
        """Odoo's text message goes to everybody in the meeting. A customer who is in it gets ours."""
        found = super()._get_events_by_alarm_to_notify(alarm_type)
        if alarm_type != "sms":
            return found
        events = self.env["calendar.event"].sudo()
        events = events.browse({i for ids in found.values() for i in ids})
        ours = events.filtered(
            lambda e: (
                e.partner_ids
                & (e.pan_booking_ids.partner_id | e.pan_booking_ids.guest_ids)
                - e.user_id.partner_id
            )
        )
        found = {a: [i for i in ids if i not in ours._ids] for a, ids in found.items()}
        return {alarm: ids for alarm, ids in found.items() if ids}
