# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from unittest.mock import patch

from freezegun import freeze_time

from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import tagged

from .common import MailCase, at


@tagged("post_install", "-at_install")
class TestReminders(MailCase):
    """The type has one a day before, a meeting can have others. The appointment is on Tuesday at 8:00 UTC."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.day = cls._alarm(1, "days")
        cls.hour = cls._alarm(1, "hours")
        cls.screen = cls._alarm(15, "minutes", "notification")
        cls.kind.reminder_ids = cls.day
        cls.start = at(3, 8)
        cls.event_vals = {
            "name": "Carla",
            "start": cls.start,
            "stop": at(3, 9),
            "user_id": cls.ann.id,
            "partner_ids": [Command.set((cls.ann.partner_id | cls.customer).ids)],
        }

    @classmethod
    def _alarm(cls, duration, interval, alarm_type="email"):
        return cls.env["calendar.alarm"].create(
            {
                "name": f"{alarm_type} {duration} {interval}",
                "alarm_type": alarm_type,
                "duration": duration,
                "interval": interval,
            }
        )

    def _import(self, alarms, state="booked"):
        event = (
            self.env["calendar.event"]
            .with_context(no_mail_to_attendees=True)
            .create({**self.event_vals, "alarm_ids": [Command.set(alarms.ids)]})
        )
        Booking = self.env["pan.appointment.booking"].sudo()
        return Booking.with_context(pan_appointment_import=True).create(
            {
                "type_id": self.kind.id,
                "partner_id": self.customer.id,
                "user_id": self.ann.id,
                "start": self.start,
                "stop": at(3, 9),
                "state": state,
                "event_id": event.id,
            }
        )

    def _run(self, first, last):
        """What the job sends the customer between two moments."""
        self._mark()
        with freeze_time(last):
            self.env["calendar.alarm_manager"].with_context(
                lastcall=first
            )._send_reminder()
        return len(self._mails(self.customer))

    def _reminded(self):
        """A day before, and an hour before."""
        return (
            self._run(at(2, 7, 55), at(2, 8, 1)),
            self._run(at(3, 6, 55), at(3, 7, 1)),
        )

    def test_as_the_type_says(self):
        booking = self._book(start=self.start)
        self.assertEqual(self._reminded(), (1, 0))
        self.kind.reminder_ids = self.hour
        self.assertEqual(self._reminded(), (0, 1))
        self.assertFalse(booking.own_reminders)

    def test_set_on_the_meeting(self):
        booking = self._book(start=self.start)
        booking.event_id.with_user(self.ann).alarm_ids = self.hour
        self.assertEqual(self._reminded(), (0, 1))
        booking.start = at(4, 8)
        self.assertEqual(booking.event_id.alarm_ids, self.hour)
        booking.start = self.start
        booking.event_id.alarm_ids = False
        self.assertEqual(self._reminded(), (0, 0))
        booking.event_id.alarm_ids = self.day
        self.assertFalse(booking.own_reminders)
        self.assertEqual(self._reminded(), (1, 0))

    def test_set_and_moved_in_one_go(self):
        booking = self._book(start=at(4, 8))
        booking.event_id.write(
            {"start": self.start, "stop": at(3, 9), "alarm_ids": self.hour.ids}
        )
        self.assertEqual(booking.start, self.start)
        self.assertEqual(booking.event_id.alarm_ids, self.hour)
        self.assertEqual(self._reminded(), (0, 1))

    def test_the_job_wakes_for_it(self):
        booking = self._book(start=self.start)
        cron = self.env.ref("calendar.ir_cron_scheduler_alarm")
        triggers = self.env["ir.cron.trigger"].sudo()
        due = [("cron_id", "=", cron.id), ("call_at", "=", at(3, 7))]
        self.assertFalse(triggers.search(due))
        booking.event_id.alarm_ids = self.hour
        self.assertTrue(triggers.search(due))

    def test_imported(self):
        """From Enterprise: what the meeting has, whatever the type has now."""
        booking = self._import(self.hour)
        self.assertEqual(self._reminded(), (0, 1))
        booking.with_context(pan_appointment_import=False).start = at(4, 8)
        self.assertEqual(booking.event_id.alarm_ids, self.hour)

    def test_imported_with_none(self):
        self._import(self.env["calendar.alarm"])
        self.assertEqual(self._reminded(), (0, 0))

    def test_imported_the_same_as_the_type(self):
        booking = self._import(self.day)
        self.assertFalse(booking.own_reminders)
        self.assertEqual(self._reminded(), (1, 0))

    def test_imported_request(self):
        """It had none yet, as it was not confirmed."""
        booking = self._import(self.env["calendar.alarm"], "request")
        booking.with_context(pan_appointment_import=False).action_confirm()
        self.assertEqual(self._reminded(), (1, 0))

    def test_same_moment_once(self):
        """1 day and 24 hours are two reminders in Odoo, and one moment for a customer."""
        both = self.day | self._alarm(24, "hours")
        booking = self._book(start=self.start)
        booking.event_id.alarm_ids = both
        self.assertEqual(self._reminded(), (1, 0))
        self.kind.reminder_ids = both
        self.assertFalse(self._book(start=at(3, 9)).own_reminders)
        self.assertEqual(self._run(at(2, 8, 55), at(2, 9, 1)), 1)

    def test_own_appointment_once(self):
        """Who has an appointment with themselves is the person and the customer."""
        self._book(start=self.start, partner_id=self.ann.partner_id.id)
        self._mark()
        with freeze_time(at(2, 8, 1)):
            self.env["calendar.alarm_manager"].with_context(
                lastcall=at(2, 7, 55)
            )._send_reminder()
        self.assertEqual(len(self._mails(self.ann.partner_id)), 1)

    def test_text_message_once(self):
        """Odoo texts everybody in the meeting, and an imported customer is in it."""
        booking = self._import(self.hour)
        alone = self.env["calendar.event"].create(
            {**self.event_vals, "alarm_ids": [Command.set(self.hour.ids)]}
        )
        manager = self.env["calendar.alarm_manager"].with_context(lastcall=at(3, 6, 55))
        with freeze_time(at(3, 7, 1)):
            found = manager._get_events_by_alarm_to_notify("email")
            self.assertCountEqual(found[self.hour.id], (booking.event_id | alone).ids)
            # As it is with Odoo's module for text messages, which need not be installed
            self.env.cr.execute(
                "UPDATE calendar_alarm SET alarm_type = 'sms' WHERE id = %s",
                (self.hour.id,),
            )
            found = manager._get_events_by_alarm_to_notify("sms")
        self.assertEqual(found, {self.hour.id: alone.ids})

    def test_calendar_of_google_or_outlook(self):
        """What one person wants for themselves there is not for the customer."""
        booking = self._book(start=self.start)
        with patch.object(type(booking.event_id), "_pan_is_linked", lambda e: True):
            booking.event_id.sudo().with_context(
                dont_notify=True
            ).alarm_ids = self.screen
        self.assertEqual(self._reminded(), (1, 0))

    def test_somebody_else(self):
        """Another colleague changes their own screen, not the mail to a customer."""
        booking = self._book(start=self.start)
        event = booking.event_id.with_user(self.bob)
        event.alarm_ids = self.day | self.screen
        self.assertEqual(self._reminded(), (1, 0))
        with self.assertRaises(AccessError):
            event.alarm_ids = self.hour
