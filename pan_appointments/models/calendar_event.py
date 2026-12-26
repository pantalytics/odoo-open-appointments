# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.exceptions import UserError


class CalendarAlarm(models.Model):
    _inherit = "calendar.alarm"

    pan_default_reminder = fields.Boolean("On New Appointment Types")


class CalendarEvent(models.Model):
    _inherit = "calendar.event"

    pan_booking_ids = fields.One2many(
        "pan.appointment.booking", "event_id", "Appointment", copy=False
    )
    pan_is_booking = fields.Boolean(
        compute="_compute_pan_is_booking", compute_sudo=True
    )

    @api.depends("pan_booking_ids")
    def _compute_pan_is_booking(self):
        for event in self:
            event.pan_is_booking = bool(event.pan_booking_ids)

    @api.model
    def _get_public_fields(self):
        return super()._get_public_fields() | {"pan_booking_ids", "pan_is_booking"}

    def write(self, vals):
        if self.env.context.get("pan_from_booking"):
            return super().write(vals)
        watched = {
            "start", "stop", "duration", "start_date", "stop_date", "allday", "active",
        } & vals.keys()  # fmt: skip
        bookings = (
            self.sudo().pan_booking_ids
            if watched or vals.get("recurrency")
            else self.env["pan.appointment.booking"]
        )
        if bookings and vals.get("recurrency"):
            raise UserError(self.env._("An appointment with a customer cannot repeat."))
        if bookings and vals.get("allday"):
            raise UserError(
                self.env._(
                    "An appointment with a customer has a start and an end time."
                )
            )
        result = super().write(vals)
        if bookings:
            if vals.get("active") is False:
                bookings._event_gone()
            elif watched - {"active"}:
                bookings._event_moved()
        return result

    def unlink(self):
        bookings = self.env["pan.appointment.booking"]
        if not self.env.context.get("pan_from_booking"):
            bookings = self.sudo().pan_booking_ids
        result = super().unlink()
        bookings.exists()._event_gone()
        return result

    def action_unlink_event(self, attendee_id=None, recurrence=False):
        """Odoo asks what mail to send. The customer of an appointment gets ours."""
        if self.sudo().pan_booking_ids:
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
        """A customer and their guests get the mails of the booking, with its link, and not Odoo's about a meeting."""
        customers = self.filtered(lambda a: a._pan_is_customer())
        if self.env.context.get("pan_reminder"):
            for event in customers.event_id:
                event.sudo().pan_booking_ids._mail_customer("reminder")
        return super(CalendarAttendee, self - customers)._notify_attendees(
            mail_template, notify_author=notify_author, force_send=force_send
        )

    def _pan_is_customer(self):
        self.ensure_one()
        booking = self.sudo().event_id.pan_booking_ids[:1]
        return bool(booking) and self.partner_id in (
            (booking.partner_id | booking.guest_ids) - booking.user_id.partner_id
        )


class CalendarAlarmManager(models.AbstractModel):
    _inherit = "calendar.alarm_manager"

    @api.model
    def _send_reminder(self):
        return super(
            CalendarAlarmManager, self.with_context(pan_reminder=True)
        )._send_reminder()
