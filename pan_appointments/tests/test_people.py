# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged

from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestPeople(AppointmentCase):
    """A person is never booked twice, and what is in their calendar counts."""

    def _meeting(self, user, start, stop, **vals):
        return self.env["calendar.event"].create(
            {"name": "Meeting", "start": start, "stop": stop, "user_id": user.id,
             "partner_ids": [Command.set(user.partner_id.ids)], **vals}
        )  # fmt: skip

    def test_meeting_blocks(self):
        event = self._meeting(self.ann, at(2, 9), at(2, 9, 30))
        self.assertEqual(self._starts(), ["02 09:00", "02 11:00"])
        event.show_as = "free"
        self.assertEqual(len(self._starts()), 3)

    def test_declined_meeting_does_not_block(self):
        event = self._meeting(self.ann, at(2, 9), at(2, 9, 30))
        event.attendee_ids.state = "declined"
        self.assertEqual(len(self._starts()), 3)

    def test_whole_day_meeting_blocks_that_day(self):
        self._meeting(
            self.ann,
            at(2, 0),
            at(2, 0),
            allday=True,
            start_date="2027-03-02",
            stop_date="2027-03-02",
        )
        self.assertEqual(self._starts(), [])
        self.assertEqual(len(self._starts(first=at(3, 0), last=at(4, 0))), 3)

    def test_archived_meeting_does_not_block(self):
        self._meeting(self.ann, at(2, 9), at(2, 10)).active = False
        self.assertEqual(len(self._starts()), 3)

    def test_booked_time_is_gone(self):
        self._online()
        self.assertEqual(self._starts(), ["02 10:00", "02 11:00"])
        with self.assertRaises(UserError):
            self._online(partner_id=self.other.id)

    def test_booking_of_another_type_blocks(self):
        short = self._type(name="Short", duration=0.5, interval=0.5)
        self._online(short, at(2, 9, 30))
        self.assertEqual(self._starts(), ["02 09:00", "02 11:00"])
        with self.assertRaises(UserError):
            self._online(start=at(2, 9))

    def test_booking_by_a_colleague_is_checked_too(self):
        self._book()
        with self.assertRaises(UserError):
            self._book(partner_id=self.other.id)
        with self.assertRaises(UserError):
            self._book(partner_id=self.other.id, start=at(2, 8, 30))
        self._book(partner_id=self.other.id, start=at(2, 9))

    def test_moving_onto_another_is_refused(self):
        self._book()
        second = self._book(start=at(2, 9), partner_id=self.other.id)
        with self.assertRaises(UserError):
            second.start = at(2, 8, 30)
        with self.assertRaises(UserError):
            second.write({"start": at(2, 8), "stop": at(2, 9)})

    def test_hours_of_somebody_archived_stay_theirs(self):
        self.kind.user_ids |= self.bob
        self.kind.slot_ids.filtered(lambda s: s.weekday == "2").user_ids = self.ann
        self.assertTrue(self._starts())
        self.ann.active = False
        self.assertFalse(self._starts())

    def test_off_in_another_company(self):
        company = self.env["res.company"].create({"name": "Other"})
        self._resource_of(self.ann, self.env.company)
        other = self._resource_of(self.ann, company)
        self.kind.company_id = self.env.company
        self.assertTrue(self._starts())
        self.env["resource.calendar.leaves"].create(
            {"name": "Off", "resource_id": other.id, "calendar_id": False,
             "company_id": company.id, "date_from": at(2, 0), "date_to": at(3, 0)}
        )  # fmt: skip
        self.assertFalse(self._starts())

    def _resource_of(self, user, company):
        return self.env["resource.resource"].create(
            {"name": user.name, "user_id": user.id, "company_id": company.id}
        )

    def test_cancelled_gives_the_time_back(self):
        booking = self._online()
        booking._cancel()
        self.assertEqual(len(self._starts()), 3)
        self._online(partner_id=self.other.id)
        with self.assertRaises(UserError):
            booking.action_book_again()

    def test_request_holds_the_time(self):
        self.kind.auto_confirm = False
        self.assertEqual(self._online().state, "request")
        self.assertEqual(len(self._starts()), 2)

    def test_two_people_are_two_bookings(self):
        self.kind.user_ids |= self.bob
        first, second = self._online(), self._online(partner_id=self.other.id)
        self.assertEqual(first.user_id | second.user_id, self.ann | self.bob)
        self.assertEqual(len(self._starts()), 2)

    def test_divided_by_the_week(self):
        self.kind.user_ids |= self.bob
        people = [self._online(start=at(day, 8)).user_id for day in (2, 3, 4, 5)]
        self.assertEqual(people.count(self.ann), 2)

    def test_chosen_person(self):
        self.kind.write(
            {"user_ids": [Command.link(self.bob.id)], "assign": "who_first"}
        )
        self.assertEqual(self._online(who=self.bob).user_id, self.bob)
        with self.assertRaises(UserError):
            self._online(who=self.bob, partner_id=self.other.id)
        self.assertEqual(
            self._online(who=self.ann, partner_id=self.other.id).user_id, self.ann
        )

    def test_nobody_else_can_be_chosen(self):
        self.kind.assign = "who_first"
        with self.assertRaises(UserError):
            self._online(who=self.bob)
        with self.assertRaises(UserError):
            self._online(who=self.env["res.users"])

    def test_opening_hours_of_one_person(self):
        self.kind.user_ids |= self.bob
        self.kind.slot_ids.filtered(lambda s: s.weekday == "2").user_ids = self.bob
        self.assertEqual(self._online().user_id, self.bob)
        with self.assertRaises(UserError):
            self._online(partner_id=self.other.id)

    def test_group(self):
        self.kind.write({"user_capacity": 3, "manage_capacity": True})
        self._online(places=2)
        self.assertEqual(len(self._starts()), 3)
        self.assertEqual(len(self._starts(places=2)), 2)
        with self.assertRaises(UserError):
            self._online(places=2, partner_id=self.other.id)
        self._online(places=1, partner_id=self.other.id)
        self.assertEqual(len(self._starts()), 2)

    def test_full_group_by_hand_says_how_many(self):
        self.kind.write({"user_capacity": 3, "manage_capacity": True})
        self._book(places=2, user_id=self.ann.id)
        with self.assertRaisesRegex(UserError, "1 places left"):
            self._book(places=2, user_id=self.ann.id, partner_id=self.other.id)
        crowd = self._book(places=9, user_id=self.ann.id, start=at(3, 8))
        self.assertEqual(crowd.warning, "There is room for 3 people.")

    def test_group_has_one_start(self):
        self.kind.write({"user_capacity": 3, "interval": 0.5})
        self._online()
        self.assertEqual(
            self._starts(), ["02 09:00", "02 10:00", "02 10:30", "02 11:00"]
        )

    def test_archived_person(self):
        self.ann.active = False
        self.assertEqual(self._starts(), [])

    def test_visitor_with_a_colleagues_address_does_not_block_them(self):
        kind = self._type(user_ids=[Command.set(self.bob.ids)])
        booking = self._online(kind, partner_id=self.ann.partner_id.id)
        self.assertEqual(len(self._starts()), 3)
        booking.event_id.attendee_ids.filtered(
            lambda a: a.partner_id == self.ann.partner_id
        ).state = "accepted"
        self.assertEqual(len(self._starts()), 2)

    # Working hours

    def _works(self, user, hours):
        """The hours on the wall in Brussels, on Tuesday."""
        calendar = self.env["resource.calendar"].create(
            {"name": user.name, "tz": "Europe/Brussels",
             "attendance_ids": [Command.clear()] + [
                 Command.create({"name": "x", "dayofweek": "1", "hour_from": a, "hour_to": b, "day_period": "morning"})
                 for a, b in hours]}
        )  # fmt: skip
        return self.env["resource.resource"].create(
            {"name": user.name, "user_id": user.id, "calendar_id": calendar.id, "tz": "Europe/Brussels",
             "company_id": user.company_id.id}
        )  # fmt: skip

    def test_working_hours(self):
        self._works(self.ann, [(10, 11)])
        self.assertEqual(self._starts(), ["02 10:00"])
        self.kind.respect_working_hours = False
        self.assertEqual(len(self._starts()), 3)

    def test_time_off_always_counts(self):
        resource = self._works(self.ann, [(8, 17)])
        self.env["resource.calendar.leaves"].create(
            {"name": "Off", "resource_id": resource.id, "calendar_id": resource.calendar_id.id,
             "date_from": at(2, 8), "date_to": at(2, 10)}
        )  # fmt: skip
        self.assertEqual(self._starts(), ["02 11:00"])
        self.kind.respect_working_hours = False
        self.assertEqual(self._starts(), ["02 11:00"])

    def test_company_closed(self):
        self.env["resource.calendar.leaves"].create(
            {"name": "Holiday", "calendar_id": self.env.company.resource_calendar_id.id,
             "date_from": at(2, 0), "date_to": at(2, 22)}
        )  # fmt: skip
        self.assertEqual(self._starts(), [])
        self.assertEqual(len(self._starts(first=at(3, 0), last=at(4, 0))), 3)
