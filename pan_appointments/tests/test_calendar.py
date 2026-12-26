# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError
from odoo.tests import tagged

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
        self.assertEqual(self.event.partner_ids, self.ann.partner_id | self.customer)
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
        self.event.with_context(dont_notify=True).write(
            {"start": at(2, 9), "stop": at(2, 10)}
        )
        self.assertEqual(self.booking.start, at(2, 9))

    def test_deleted_in_the_calendar(self):
        self.event.with_user(self.ann).action_unlink_event()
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
        self.booking.action_confirm()
        self.assertTrue(self.event.active)

    def test_booked_again_after_the_meeting_was_deleted(self):
        self.event.unlink()
        self.booking.action_confirm()
        self.assertTrue(self.booking.event_id.active)

    def test_cannot_repeat(self):
        with self.assertRaises(UserError):
            self.event.write({"recurrency": True, "rrule_type": "weekly", "count": 3})
        with self.assertRaises(UserError):
            self.event.allday = True

    def test_colleague_added_to_the_meeting_stays(self):
        self.event.partner_ids |= self.bob.partner_id
        self.booking.start = at(3, 8)
        self.assertIn(self.bob.partner_id, self.event.partner_ids)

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
