# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models


class AppointmentBooking(models.Model):
    """When the customer is reminded: as the type says, until somebody sets other reminders on the meeting."""

    _inherit = "pan.appointment.booking"

    # On the booking and not only on the meeting: Google and Outlook write there what one person wants for themselves
    own_reminders = fields.Boolean("Other Reminders", copy=False, readonly=True)
    reminder_ids = fields.Many2many(
        "calendar.alarm", string="Reminders", copy=False, readonly=True
    )

    def _get_reminders(self):
        self.ensure_one()
        return self.reminder_ids if self.own_reminders else self.type_id.reminder_ids

    def _take_reminders(self):
        """What is on the meeting counts from now on. The same as the type has: then it follows the type again."""
        for booking in self.sudo():
            alarms = booking.event_id.alarm_ids
            before = booking._get_reminders()
            changed = self._to_customer((before | alarms) - (before & alarms))
            if changed and not self.env.su:
                booking.sudo(False)._check_handle()
            own = alarms != booking.type_id.reminder_ids
            booking.write(
                {
                    "own_reminders": own,
                    "reminder_ids": [fields.Command.set(alarms.ids if own else [])],
                }
            )
        self.sudo()._schedule_reminders()

    def _has_meeting_reminders(self):
        """Of what Migrate brings: a request without any gets those of its type once it is confirmed."""
        return self._is_coming() and bool(
            self.event_id.alarm_ids or self.event_id and self.state == "booked"
        )

    def _to_customer(self, alarms):
        """The others are a message on the screen of a colleague."""
        return alarms.filtered(lambda a: a.alarm_type != "notification")

    @api.model
    def _remind_customers(self):
        """What came due since the last time. Called by Odoo's job for reminders."""
        now = fields.Datetime.now()
        since = self.env.context.get("lastcall") or now - timedelta(weeks=1)
        alarms = self._to_customer(self.env["calendar.alarm"].search([]))
        if not alarms:
            return
        ahead = timedelta(minutes=max(alarms.mapped("duration_minutes")) + 1)
        coming = self.search(
            [("state", "=", "booked"), ("start", ">", now), ("start", "<", now + ahead)]
        )
        for booking in coming:
            told = set()
            for alarm in booking._get_reminders() & alarms:
                due = booking.start - timedelta(minutes=alarm.duration_minutes)
                # Who booked after that moment knows. 1 day and 24 hours is one moment
                moment = (due, alarm.alarm_type)
                if max(since, booking.create_date) <= due < now and moment not in told:
                    told.add(moment)
                    booking._remind(alarm)

    def _remind(self, alarm):
        self.ensure_one()
        if alarm.alarm_type == "email":
            # Who has an appointment with themselves is reminded by Odoo, as the person
            person = self.user_id.partner_id
            self._mail_customers(
                "reminder", (self.partner_id | self.guest_ids) - person
            )
        elif alarm.alarm_type == "sms" and self.phone:
            # Only with Odoo's module for text messages
            _ = self.with_context(lang=self._get_lang()).env._
            self._message_sms(
                body=_(
                    "Reminder: %(what)s, %(when)s.",
                    what=self.type_id.name,
                    when=self.when,
                ),
                sms_numbers=[self.phone],
            )

    def _schedule_reminders(self):
        """Wake Odoo's job for reminders at the right moments."""
        now = fields.Datetime.now()
        moments = {
            booking.start - timedelta(minutes=alarm.duration_minutes)
            for booking in self
            for alarm in self._to_customer(booking._get_reminders())
        }
        if moments := sorted(m for m in moments if m > now):
            cron = self.env.ref("calendar.ir_cron_scheduler_alarm").sudo()
            cron._trigger(at=moments)
