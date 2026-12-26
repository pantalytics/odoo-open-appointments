# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta
from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged

from ..models.booking import RAW
from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestCalendar(AppointmentCase):
    """The booking and its meeting stay the same, whichever of the two is changed."""

    def setUp(self):
        super().setUp()
        self.booking = self._online()
        self.event = self.booking.event_id

    def test_meeting(self):
        self.assertEqual((self.event.start, self.event.stop), (at(2, 8), at(2, 9)))
        # Not the customer: Google and Outlook would invite them, and every colleague reads who is in a meeting
        self.assertEqual(self.event.partner_ids, self.ann.partner_id)
        self.assertEqual(self.event.user_id, self.ann)
        self.assertEqual(set(self.event.attendee_ids.mapped("state")), {"accepted"})

    def test_moved_in_the_calendar(self):
        self.event.with_user(self.ann).write({"start": at(3, 8), "stop": at(3, 9)})
        self.assertEqual((self.booking.start, self.booking.stop), (at(3, 8), at(3, 9)))

    def test_moved_onto_another(self):
        self._online(start=at(2, 9), partner_id=self.other.id)
        with self.assertRaises(UserError):
            self.event.with_user(self.ann).write({"start": at(2, 9), "stop": at(2, 10)})

    def test_moved_from_outside(self):
        """Google and Outlook moved it already."""
        self._online(start=at(2, 9), partner_id=self.other.id)
        self._linked()
        self.event.with_context(dont_notify=True).write(
            {"start": at(2, 9), "stop": at(2, 10)}
        )
        self.assertEqual(self.booking.start, at(2, 9))

    def test_deleted_in_the_calendar(self):
        self.event.with_user(self.ann).unlink()
        self.assertEqual(self.booking.state, "cancelled")
        self.assertFalse(self.event.exists())
        self.assertEqual(len(self._starts()), 3)

    def test_archived_in_the_calendar(self):
        self.event.active = False
        self.assertEqual(self.booking.state, "cancelled")

    def test_two_deleted(self):
        second = self._online(start=at(2, 9), partner_id=self.other.id)
        (self.event | second.event_id).unlink()
        self.assertEqual((self.booking | second).mapped("state"), ["cancelled"] * 2)

    def test_booked_again(self):
        self.booking._cancel()
        self.assertFalse(self.event.active)
        self.booking.action_book_again()
        self.assertTrue(self.event.active)

    def test_booked_again_after_the_meeting_was_deleted(self):
        self.event.unlink()
        self.booking.action_book_again()
        self.assertTrue(self.booking.event_id.active)

    def test_cannot_repeat(self):
        with self.assertRaises(UserError):
            self.event.write({"recurrency": True, "rrule_type": "weekly", "count": 3})
        with self.assertRaises(UserError):
            self.event.allday = True

    def test_trash_can_asks_first(self):
        """In the calendar one click on it would cancel, and tell the customer."""
        action = self.event.with_user(self.ann).action_unlink_event()
        self.assertEqual(action["res_model"], "pan.appointment.cancel")
        self.assertTrue(self.event.exists())
        self.assertEqual(self.booking.state, "booked")
        self.booking._cancel()
        self.event.with_user(self.ann).action_unlink_event()
        self.assertFalse(self.event.exists())

    def test_outside_is_not_refused(self):
        """An error would stop the whole synchronization of that person."""
        self._linked()
        self.event.with_context(dont_notify=True).write(
            {"allday": True, "start_date": at(3, 0), "stop_date": at(3, 0)}
        )
        self.assertEqual(self.booking.start, at(2, 8))

    def test_written_as_the_person(self):
        """A linked calendar is that of the person, not of who books."""
        seen = []
        Event = type(self.env["calendar.event"])
        original = Event.write

        def write(event, vals):
            seen.append(event.env.uid)
            return original(event, vals)

        with patch.object(Event, "write", write):
            self.booking.start = at(3, 8)
        self.assertEqual(set(seen), {self.ann.id})

    def test_other_person_in_a_linked_calendar(self):
        """There a meeting cannot change hands: it goes, and the other gets one."""
        self.kind.user_ids |= self.bob
        self.event.partner_ids |= self.other
        Event = type(self.env["calendar.event"])
        with patch.object(Event, "_pan_is_linked", lambda event: True):
            self.booking.user_id = self.bob
        self.assertFalse(self.event.exists())
        self.assertEqual(self.booking.state, "booked")
        self.assertEqual(self.booking.event_id.user_id, self.bob)
        self.assertEqual(
            self.booking.event_id.partner_ids, self.bob.partner_id | self.other
        )

    def test_restored_meeting_keeps_its_time(self):
        self.booking._cancel()
        self.event.active = True
        self.assertEqual(self.booking.state, "cancelled")
        self.assertEqual(len(self._starts()), 2)

    def test_colleague_added_to_the_meeting_stays(self):
        self.event.partner_ids |= self.bob.partner_id
        self.booking.start = at(3, 8)
        self.assertIn(self.bob.partner_id, self.event.partner_ids)
        self.booking.guest_ids = self.other
        self.assertIn(self.bob.partner_id, self.event.partner_ids)
        self.kind.user_ids |= self.bob
        self.booking.user_id = self.bob
        self.assertEqual(self.event.partner_ids, self.bob.partner_id)

    def test_other_person(self):
        self.kind.user_ids |= self.bob
        self.booking.user_id = self.bob
        self.assertEqual(self.event.user_id, self.bob)
        self.assertNotIn(self.ann.partner_id, self.event.partner_ids)

    def test_answers_are_not_in_the_meeting(self):
        """Every colleague reads a meeting."""
        self.assertNotIn("carla@example.com", self.event.description or "")

    def test_customer_added_to_an_ordinary_meeting(self):
        event = self.env["calendar.event"].create(
            {"name": "x", "start": at(4, 8), "stop": at(4, 9)}
        )
        event.write({"start": at(4, 9), "stop": at(4, 10)})
        event.unlink()
        self.assertFalse(event.exists())

    def _linked(self):
        patcher = patch.object(
            type(self.env["calendar.event"]), "_pan_is_linked", lambda event: True
        )
        self.startPatcher(patcher)

    def test_context_does_not_switch_the_check_off(self):
        """Anybody can send what the synchronization says."""
        self._online(start=at(2, 9), partner_id=self.other.id)
        with self.assertRaises(UserError):
            self.event.with_user(self.ann).with_context(dont_notify=True).write(
                {"start": at(2, 9), "stop": at(2, 10)}
            )

    def test_reminder_after_a_move_from_outside(self):
        self.kind.reminder_ids = self.env.ref("calendar.alarm_mail_1")
        self._linked()
        self.event.with_context(dont_notify=True).write(
            {"start": at(4, 8), "stop": at(4, 9)}
        )
        alarm = self.kind.reminder_ids
        due = at(4, 8) - timedelta(minutes=alarm.duration_minutes)
        cron = self.env.ref("calendar.ir_cron_scheduler_alarm")
        self.assertTrue(
            self.env["ir.cron.trigger"]
            .sudo()
            .search([("cron_id", "=", cron.id), ("call_at", "=", due)])
        )

    def test_video_link_stays_with_another_person(self):
        """The customer has it in their mail."""
        kind = self._type(
            videocall="discuss", user_ids=[Command.set((self.ann | self.bob).ids)]
        )
        booking = self._online(kind, start=at(3, 8), user_id=self.ann.id)
        link = booking.event_id.videocall_location
        self.assertTrue(link)
        self._linked()
        booking.user_id = self.bob
        self.assertEqual(booking.event_id.user_id, self.bob)
        self.assertEqual(booking.event_id.videocall_location, link)

    def test_customer_of_an_imported_meeting_goes(self):
        """Google and Outlook would mail them."""
        self.event.with_context(pan_from_booking=RAW).partner_ids |= (
            self.booking.partner_id | self.bob.partner_id
        )
        self.booking.start = at(3, 8)
        self.assertEqual(
            self.event.partner_ids, self.ann.partner_id | self.bob.partner_id
        )
