# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import datetime

from freezegun import freeze_time
from psycopg2 import IntegrityError

from odoo.exceptions import ValidationError
from odoo.fields import Command
from odoo.tests import BaseCase, tagged
from odoo.tools import mute_logger

from ..tools import exists, invert, merge, overlaps, peak, to_local, to_utc
from .common import BRUSSELS, AppointmentCase, at


@tagged("post_install", "-at_install")
class TestTools(BaseCase):
    def test_clock_changes(self):
        # 2:30 is not there on March 28, and twice on October 31
        self.assertFalse(exists(datetime(2027, 3, 28, 2, 30), BRUSSELS))
        self.assertEqual(
            to_utc(datetime(2027, 10, 31, 2, 30), BRUSSELS),
            datetime(2027, 10, 31, 0, 30),
        )
        self.assertEqual(
            to_local(datetime(2027, 10, 31, 1, 30), BRUSSELS),
            datetime(2027, 10, 31, 2, 30),
        )
        self.assertEqual(
            to_utc(datetime(2027, 3, 28, 3, 0), BRUSSELS), datetime(2027, 3, 28, 1, 0)
        )

    def test_intervals(self):
        merged = merge([(5, 6), (1, 3), (2, 4), (8, 8)])
        self.assertEqual(merged, [(1, 4), (5, 6)])
        self.assertEqual(invert(merged, 0, 9), [(0, 1), (4, 5), (6, 9)])
        self.assertEqual(invert([], 0, 9), [(0, 9)])
        self.assertEqual(invert([(0, 20)], 2, 9), [])
        self.assertEqual(peak([(1, 5, 2), (3, 8, 3), (5, 9, 4)], 0, 10), 7)
        self.assertEqual(peak([(1, 5, 2), (5, 9, 4)], 5, 6), 4)

    def test_overlaps(self):
        busy = [(at(2, 9), at(2, 10)), (at(2, 12), at(2, 13))]
        self.assertFalse(overlaps(busy, at(2, 10), at(2, 12)))
        self.assertFalse(overlaps(busy, at(2, 8), at(2, 9)))
        self.assertTrue(overlaps(busy, at(2, 9, 59), at(2, 11)))
        self.assertTrue(overlaps(busy, at(2, 8), at(2, 14)))
        self.assertTrue(overlaps(busy, at(2, 12, 15), at(2, 12, 30)))
        self.assertFalse(overlaps([], at(2, 8), at(2, 14)))


@tagged("post_install", "-at_install")
class TestTimes(AppointmentCase):
    """When a type can be booked."""

    def test_hours_of_a_day(self):
        self.assertEqual(self._starts(), ["02 09:00", "02 10:00", "02 11:00"])

    def test_last_time_fits_in_the_hours(self):
        self.kind.write({"duration": 1.5, "interval": 0.5})
        self.assertEqual(
            self._starts(), ["02 09:00", "02 09:30", "02 10:00", "02 10:30"]
        )

    def test_only_on_open_days(self):
        self.kind.slot_ids.filtered(lambda s: s.weekday == "2").unlink()
        self.assertEqual(self._starts(), [])
        self.assertEqual(len(self._starts(last=at(4, 0))), 3)

    def test_two_openings_that_overlap_offer_a_time_once(self):
        self.kind.slot_ids = [
            Command.create({"weekday": "2", "start_hour": 10, "end_hour": 13})
        ]
        self.assertEqual(
            self._starts(), ["02 09:00", "02 10:00", "02 11:00", "02 12:00"]
        )

    def test_book_ahead(self):
        self.kind.min_schedule_hours = 25.5
        self.assertEqual(self._starts(), ["02 11:00"])

    def test_not_in_the_past(self):
        self.assertEqual(
            self._starts(first=at(1, 0), last=at(2, 0)),
            ["01 09:00", "01 10:00", "01 11:00"],
        )
        with freeze_time(at(1, 8, 1)):
            self.assertEqual(
                self._starts(first=at(1, 0), last=at(2, 0)), ["01 10:00", "01 11:00"]
            )

    def test_not_further_than_the_limit(self):
        self.kind.max_schedule_days = 2
        days = {s[:2] for s in self._starts(first=at(1, 0), last=at(20, 0))}
        self.assertEqual(days, {"01", "02", "03"})

    def test_wall_clock_stays_when_the_clock_changes(self):
        self.kind.max_schedule_days = 60
        before = self.kind._get_free(at(27, 0), at(28, 0))
        after = self.kind._get_free(at(28, 0), at(29, 0))
        self.assertEqual(before[0][0], at(27, 8))
        self.assertEqual(after[0][0], at(28, 7))

    def test_hour_the_clock_skips_is_not_offered(self):
        self.kind.max_schedule_days = 60
        self.kind.slot_ids.write({"start_hour": 1, "end_hour": 5})
        self.assertEqual(
            self._starts(first=at(27, 23), last=at(28, 20)),
            ["28 01:00", "28 03:00", "28 04:00"],
        )

    def test_until_midnight(self):
        self.kind.slot_ids.write({"start_hour": 22, "end_hour": 24})
        self.assertEqual(self._starts(last=at(3, 0)), ["02 22:00", "02 23:00"])

    def test_period(self):
        self.kind.write(
            {
                "category": "punctual",
                "start_datetime": at(3, 9),
                "end_datetime": at(5, 9),
            }
        )
        starts = self._starts(first=at(1, 0), last=at(20, 0))
        self.assertEqual(
            starts,
            ["03 10:00", "03 11:00", "04 09:00", "04 10:00", "04 11:00", "05 09:00"],
        )

    def test_period_needs_both_ends(self):
        with self.assertRaises(ValidationError):
            self.kind.category = "punctual"
        with self.assertRaises(ValidationError):
            self.kind.write(
                {
                    "category": "punctual",
                    "start_datetime": at(5, 9),
                    "end_datetime": at(3, 9),
                }
            )

    def _custom(self, **vals):
        return self._type(
            category="custom",
            slot_ids=[Command.create({"slot_type": "unique", **vals})],
        )

    def test_fixed_time(self):
        kind = self._custom(start_datetime=at(2, 13), end_datetime=at(2, 15, 30))
        free = kind._get_free(at(2, 0), at(3, 0))
        self.assertEqual([f[:2] for f in free], [(at(2, 13), at(2, 15, 30))])

    def test_fixed_time_far_ahead(self):
        kind = self._custom(
            start_datetime=at(2, 13, month=9), end_datetime=at(2, 14, month=9)
        )
        self.assertEqual(kind._get_first_free(at(1, 8)), at(2, 13, month=9))

    def test_fixed_whole_day(self):
        kind = self._custom(
            start_datetime=at(2, 11), end_datetime=at(2, 11), allday=True
        )
        free = kind._get_free(at(1, 9), at(4, 0))
        self.assertEqual([f[:2] for f in free], [(at(1, 23), at(2, 23))])

    def test_any_time_follows_the_working_hours(self):
        kind = self._type(category="anytime", slot_ids=[])
        self.assertEqual(len(self._starts(kind, first=at(2, 23), last=at(3, 23))), 24)

    def test_first_free_time(self):
        self.kind.max_schedule_days = 90
        self.kind.slot_ids.unlink()
        self.assertFalse(self.kind._get_first_free(at(1, 8)))
        self.kind.write(
            {
                "category": "punctual",
                "start_datetime": at(20, 0, month=5),
                "end_datetime": at(25, 0, month=5),
            }
        )
        self.kind.slot_ids = [
            Command.create({"weekday": "5", "start_hour": 9, "end_hour": 10})
        ]
        self.assertEqual(self.kind._get_first_free(at(1, 8)), at(21, 7, month=5))

    def test_opening_hours_make_sense(self):
        for start, stop in ((12, 9), (9, 9), (-1, 9), (9, 25)):
            with self.assertRaises(ValidationError), self.cr.savepoint():
                self.kind.slot_ids[0].write({"start_hour": start, "end_hour": stop})

    @mute_logger("odoo.sql_db")
    def test_numbers_make_sense(self):
        for vals in (
            {"duration": 0},
            {"interval": 0},
            {"user_capacity": 0},
            {"min_schedule_hours": -1},
        ):
            with self.assertRaises(IntegrityError), self.cr.savepoint():
                self.kind.write(vals)

    def test_copy(self):
        self.kind.is_published = True
        copy = self.kind.copy()
        self.assertEqual(len(copy.slot_ids), 7)
        self.assertFalse(copy.is_published)
        self.assertFalse(copy.booking_ids)
        self.assertEqual(copy.name, "Advice (copy)")
