# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from time import perf_counter

from psycopg2 import IntegrityError

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestResources(AppointmentCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.two = cls._resource("Two", capacity=2)
        cls.four = cls._resource("Four", capacity=4)
        cls.six = cls._resource("Six", capacity=6)
        cls.tables = cls.two | cls.four | cls.six
        cls.lunch = cls._type(
            name="Lunch", based_on="resources", user_ids=[], manage_capacity=True,
            resource_ids=[Command.set(cls.tables.ids)],
        )  # fmt: skip

    def test_smallest_that_fits(self):
        self.assertEqual(self._online(self.lunch, places=3).resource_ids, self.four)
        self.assertEqual(self._online(self.lunch, places=3).resource_ids, self.six)
        with self.assertRaises(UserError):
            self._online(self.lunch, places=3)
        self.assertEqual(self._online(self.lunch, places=1).resource_ids, self.two)
        self.assertNotIn("02 09:00", self._starts(self.lunch))

    def test_too_many_people(self):
        self.assertFalse(self._starts(self.lunch, places=7))

    def test_combined(self):
        self.two.linked_resource_ids = self.four
        self.six.active = False
        booking = self._online(self.lunch, places=5)
        self.assertEqual(booking.resource_ids, self.two | self.four)
        self.assertEqual(sum(booking.line_ids.mapped("capacity_reserved")), 5)
        self.assertFalse(self.lunch._get_free(at(2, 8), at(2, 8, 1)))

    def test_shared(self):
        self.lunch.resource_ids = self.six
        self.six.shareable = True
        self._online(self.lunch, places=4)
        self.assertIn("02 09:00", self._starts(self.lunch, places=2))
        self.assertNotIn("02 09:00", self._starts(self.lunch, places=3))
        self._online(self.lunch, places=2)
        with self.assertRaises(UserError):
            self._online(self.lunch, places=1)

    def test_room_without_counting_people(self):
        room = self._resource(capacity=8, shareable=True)
        kind = self._type(
            based_on="resources", user_ids=[], resource_ids=[Command.set(room.ids)]
        )
        self._online(kind)
        self.assertNotIn("02 09:00", self._starts(kind))

    def test_room_of_two_types(self):
        dinner = self._type(
            name="Dinner",
            based_on="resources",
            user_ids=[],
            resource_ids=[Command.set(self.two.ids)],
        )
        self._online(dinner)
        self.lunch.resource_ids = self.two
        self.assertEqual(self._starts(self.lunch), ["02 10:00", "02 11:00"])

    def test_by_hand(self):
        booking = self._book(self.lunch, places=2)
        self.assertEqual(booking.resource_ids, self.two)
        booking.resource_ids = self.six
        self.assertEqual(booking.line_ids.capacity_used, 6)
        with self.assertRaises(UserError):
            self._book(self.lunch, resource_ids=[Command.set(self.six.ids)])

    def test_more_people_by_hand(self):
        booking = self._book(self.lunch, places=2)
        booking.places = 5
        self.assertEqual(booking.line_ids.capacity_reserved, 5)

    def test_shared_room_is_never_too_full(self):
        self.lunch.resource_ids = self.four
        self.four.shareable = True
        first = self._book(self.lunch, places=2)
        second = self._book(self.lunch, places=2, partner_id=self.other.id)
        with self.assertRaises(UserError):
            first.places = 4
        with self.assertRaises(UserError):
            (first | second).places = 3
        second._cancel()
        first.places = 4
        self.assertEqual(first.line_ids.capacity_used, 4)
        self.assertNotIn("02 09:00", self._starts(self.lunch))

    def test_too_many_or_closed_is_told(self):
        """Who plans may squeeze in a chair, and is told."""
        booking = self._book(
            self.lunch, places=2, resource_ids=[Command.set(self.two.ids)]
        )
        self.assertFalse(booking.warning)
        booking.places = 5
        self.assertEqual(booking.warning, "There is room for 2 people.")
        booking.places = 2
        self.env["resource.calendar.leaves"].create(
            {"name": "Paint", "resource_id": self.two.resource_id.id, "calendar_id": False,
             "date_from": at(2, 0), "date_to": at(2, 23)}
        )  # fmt: skip
        booking.invalidate_recordset(["warning"])
        self.assertEqual(booking.warning, f"{self.two.name} is closed at this time.")

    def test_empty_shared_room_is_not_too_full_either(self):
        self.lunch.resource_ids = self.four
        self.four.shareable = True
        with self.assertRaises(UserError):
            self._book(self.lunch, places=10, resource_ids=[Command.set(self.four.ids)])
        booking = self._book(self.lunch, places=2)
        with self.assertRaises(UserError):
            booking.places = 9

    def test_shared_room_in_a_type_that_takes_it_whole(self):
        self.lunch.resource_ids = self.four
        self.four.shareable = True
        meeting = self._type(
            name="Meeting", based_on="resources", user_ids=[],
            resource_ids=[Command.set(self.four.ids)],
        )  # fmt: skip
        self._online(self.lunch, places=1)
        self.assertNotIn("02 09:00", self._starts(meeting))
        with self.assertRaises(UserError):
            self._book(meeting)

    def test_other_room_at_the_same_time(self):
        self.lunch.assign = "time_first"
        booking = self._online(self.lunch, who=self.four)
        self.assertEqual(booking.resource_ids, self.four)
        booking._move_online(at(2, 8), self.six)
        self.assertEqual(booking.resource_ids, self.six)

    def test_hours_of_an_archived_room_stay_theirs(self):
        self.lunch.slot_ids.filtered(lambda s: s.weekday == "2").resource_ids = self.two
        self.assertTrue(self._starts(self.lunch, places=2))
        self.assertFalse(self._starts(self.lunch, places=3))
        self.two.active = False
        self.assertFalse(self._starts(self.lunch))

    def test_by_hand_not_in_a_closed_room(self):
        self.env["pan.appointment.close"].create(
            {"resource_ids": [Command.set(self.two.ids)],
             "start": at(2, 0), "stop": at(3, 0)}
        ).action_apply()  # fmt: skip
        self.assertEqual(self._book(self.lunch).resource_ids, self.four)

    def test_emptied_by_hand(self):
        booking = self._book(self.lunch)
        booking.resource_ids = False
        self.assertTrue(booking.line_ids)

    def test_flexible_hours(self):
        """So many hours a week says nothing about when: the same answer for a day and for a month."""
        self.tables.resource_calendar_id = self.env["resource.calendar"].create(
            {"name": "Flexible", "flexible_hours": True, "hours_per_day": 1,
             "full_time_required_hours": 5, "tz": "Europe/Brussels"}
        )  # fmt: skip
        one = self._starts(self.lunch)
        self.assertEqual(len(one), 3)
        self.assertEqual(
            [
                x
                for x in self._starts(self.lunch, first=at(1, 0), last=at(9, 0))
                if x.startswith("02")
            ],
            one,
        )

    def test_open_until_midnight(self):
        self.lunch.slot_ids.filtered(lambda s: s.weekday == "2").write(
            {"start_hour": 22, "end_hour": 24}
        )
        self.tables.resource_calendar_id = self.env["resource.calendar"].create(
            {"name": "Evening", "tz": "Europe/Brussels", "attendance_ids": [Command.clear(), Command.create(
                {"name": "x", "dayofweek": "1", "hour_from": 16, "hour_to": 24, "day_period": "afternoon"})]}
        )  # fmt: skip
        self.assertEqual(self._starts(self.lunch), ["02 22:00", "02 23:00"])

    def test_many_linked_tables(self):
        """Anybody can ask for a table for thirty, as often as they like."""
        tables = self.env["pan.appointment.resource"].create(
            [{"name": f"T{i}", "capacity": 2 + i % 3} for i in range(30)]
        )
        for one, other in zip(tables, tables[1:]):
            one.linked_resource_ids = other
        self.lunch.write({"resource_ids": [Command.set(tables.ids)], "interval": 0.25})
        for i in range(12):
            self._online(self.lunch, at(2, 8, 5 * i % 60 // 15 * 15), places=2)
        started = perf_counter()
        self._starts(self.lunch, last=at(31, 0), places=30)
        self.assertLess(perf_counter() - started, 2)

    def test_closed(self):
        wizard = self.env["pan.appointment.close"].create(
            {
                "resource_ids": [Command.set(self.tables.ids)],
                "start": at(2, 9),
                "stop": at(2, 10),
            }
        )
        booking = self._online(self.lunch, at(2, 9))
        action = wizard.action_apply()
        self.assertEqual(action["domain"], [("id", "in", booking.ids)])
        self.assertEqual(booking.state, "booked")
        self.assertEqual(self._starts(self.lunch), ["02 09:00", "02 11:00"])

    def test_working_hours(self):
        calendar = self.env["resource.calendar"].create(
            {"name": "Tuesday", "tz": "Europe/Brussels", "attendance_ids": [Command.clear(), Command.create(
                {"name": "x", "dayofweek": "1", "hour_from": 10, "hour_to": 12, "day_period": "morning"})]}
        )  # fmt: skip
        self.tables.resource_calendar_id = calendar
        self.tables.resource_id.tz = "America/New_York"
        self.assertEqual(self._starts(self.lunch), ["02 10:00", "02 11:00"])
        self.assertFalse(self._starts(self.lunch, first=at(3, 0), last=at(4, 0)))

    def test_no_working_hours_is_always_open(self):
        self.assertFalse(self.two.resource_calendar_id)
        self.assertEqual(self.two.resource_id.resource_type, "material")

    def test_by_hand_above_a_part(self):
        self.lunch.manual_above = 0.5  # of 12 places
        self.assertEqual(self._online(self.lunch, places=4).state, "booked")
        self.assertEqual(self._online(self.lunch, places=4).state, "request")

    def test_moving_keeps_a_place(self):
        booking = self._online(self.lunch, places=6)
        booking.with_context(pan_online=True)._move_online(at(2, 9), self.tables)
        self.assertEqual((booking.start, booking.resource_ids), (at(2, 9), self.six))
        self.assertEqual(booking.line_ids.start, at(2, 9))

    def test_moving_a_little_is_not_in_its_own_way(self):
        self.lunch.interval = 0.5
        booking = self._online(self.lunch, places=6)
        booking._move_online(at(2, 8, 30), self.tables)
        self.assertEqual(booking.start, at(2, 8, 30))

    @mute_logger("odoo.sql_db")
    def test_not_deleted_while_booked(self):
        self._online(self.lunch, places=6)
        with self.assertRaises(IntegrityError), self.cr.savepoint():
            self.six.unlink()

    def test_copy(self):
        copy = self.two.copy()
        self.assertEqual((copy.name, copy.capacity), ("Two (copy)", 2))
        self.assertNotEqual(copy.resource_id, self.two.resource_id)
        self.assertFalse(copy.resource_calendar_id)
