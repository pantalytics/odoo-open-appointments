# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import time

from odoo.addons.pan_appointments.tests.common import BRUSSELS, at
from odoo.fields import Command
from odoo.tests import tagged

from .common import TimelineCase


@tagged("post_install", "-at_install")
class TestRows(TimelineCase):
    """Who and what is on the timeline, when they are there, and how full it is. Open from 9 to 12 in Brussels."""

    def _leave(self, resource, start, stop, name="Surgery"):
        return self.env["resource.calendar.leaves"].create(
            {
                "name": name,
                "resource_id": resource.id,
                "calendar_id": resource.calendar_id.id,
                "date_from": start,
                "date_to": stop,
            }
        )

    def _worker(self, user, **vals):
        calendar = self.env["resource.calendar"].create(
            {
                "name": "Mornings",
                "tz": BRUSSELS,
                "attendance_ids": [
                    Command.clear(),
                    *(
                        Command.create(
                            {
                                "name": "x",
                                "dayofweek": str(d),
                                "hour_from": 10,
                                "hour_to": 12,
                            }
                        )
                        for d in range(5)
                    ),
                ],
            }
        )
        return self.env["resource.resource"].create(
            {
                "name": user.name,
                "user_id": user.id,
                "calendar_id": calendar.id,
                "tz": BRUSSELS,
                **vals,
            }
        )

    # Rows

    def test_also_without_bookings(self):
        self.kind.user_ids = self.ann | self.bob
        self.assertEqual(self._rows("user_id"), ["Ann", "Bob"])
        self.assertEqual(self._rows("resource_ids"), ["Two", "Four", "Eight"])

    def test_what_is_searched_for(self):
        self.kind.user_ids = self.ann | self.bob
        cleo = self._user("cleo")
        other = self._type(name="Other", user_ids=[Command.set(cleo.ids)])
        rows = lambda *d: self._rows("user_id", domain=d)  # noqa: E731
        self.assertEqual(rows(("type_id", "=", other.id)), ["Cleo"])
        self.assertEqual(rows(("type_id", "ilike", "advi")), ["Ann", "Bob"])
        self.assertEqual(rows(("user_id", "ilike", "bo")), ["Bob"])
        self.assertEqual(rows(("user_id", "=", self.ann.id)), ["Ann"])
        self.assertEqual(
            rows("|", ("user_id", "=", self.ann.id), ("user_id", "=", cleo.id)),
            ["Ann", "Cleo"],
        )
        self.assertEqual(
            rows(("user_id", "!=", False), ("state", "!=", "cancelled")),
            ["Ann", "Bob", "Cleo"],
        )
        self.assertEqual(
            self._rows("resource_ids", domain=[("resource_ids", "ilike", "fo")]),
            ["Four"],
        )

    def test_employee_sees_their_own(self):
        self.kind.user_ids = self.ann | self.bob
        mine = self._book()
        self._book(user_id=self.bob.id, partner_id=self.other.id)
        data = self._load("user_id", self.ann)
        self.assertEqual([row["name"] for row in data["rows"]], ["Ann"])
        self.assertEqual([r["id"] for r in data["records"]], mine.ids)
        self.assertEqual(set(data["info"]), {self.ann.id})
        # Tables of what they are responsible for
        self.assertEqual(self._rows("resource_ids", self.ann), ["Two", "Four", "Eight"])
        self.assertEqual(self._rows("resource_ids", self.bob), [])
        searched = self._load(
            "user_id", self.ann, domain=[("type_id", "=", self.kind.id)]
        )
        self.assertEqual([row["name"] for row in searched["rows"]], ["Ann"])

    def test_other_company(self):
        company = self.env["res.company"].create({"name": "Elsewhere"})
        self.env.user.company_ids += company
        cleo = self._user(
            "cleo",
            "pan_appointments.group_user",
            company_id=company.id,
            company_ids=[Command.set(company.ids)],
        )
        table = self._resource("Theirs", company_id=company.id)
        self._type(
            name="Theirs",
            company_id=company.id,
            user_id=cleo.id,
            user_ids=[Command.set(cleo.ids)],
        )
        self.kind.company_id = self.env.company
        self.assertEqual(self._rows("user_id"), ["Ann"])
        self.assertNotIn(table.name, self._rows("resource_ids"))
        self.assertEqual(self._rows("user_id", cleo), ["Cleo"])
        self.assertEqual(self._rows("resource_ids", cleo), ["Theirs"])

    def test_archived_table_with_a_booking(self):
        booking = self._dine(self.four)
        self.four.active = False
        data = self._load("resource_ids")
        self.assertNotIn(self.four.id, [row["id"] for row in data["rows"]])
        self.assertEqual(data["records"][0]["resource_ids"], self.four.ids)
        self.assertEqual(data["names"]["resource_ids"], {self.four.id: "Four"})
        self.assertEqual(data["records"][0]["id"], booking.id)

    # Closed

    def _closed(self, field, record, reason=False, **kwargs):
        info = self._load(field, **kwargs)["info"][record.id]
        return [x[:2] for x in info["unavailable"] if x[2] == reason]

    def test_opening_hours(self):
        for field, record in (("user_id", self.ann), ("resource_ids", self.four)):
            self.assertEqual(
                self._closed(field, record),
                [(at(1, 23), at(2, 8)), (at(2, 11), at(2, 23))],
            )
            info = self._load(field)["info"][record.id]
            self.assertEqual(info["capacity"], 3)

    def test_opening_hours_when_the_clock_changes(self):
        data = self.env["pan.appointment.booking"].with_user(self.desk).pan_gantt_load(
            [], ["user_id"], "start", "stop", ["user_id"],
            {"start": "2027-03-27 23:00:00", "stop": "2027-03-28 22:00:00",
             "first_day": "2027-03-28", "last_day": "2027-03-28"},
        )  # fmt: skip
        closed = data["info"][self.ann.id]["unavailable"]
        self.assertEqual(
            [x[:2] for x in closed],
            [(at(27, 23), at(28, 7)), (at(28, 10), at(28, 22))],
        )

    def test_opening_hours_for_some(self):
        self.dinner.slot_ids[1].resource_ids = self.two
        self.dinner.slot_ids[1].end_hour = 11
        self.assertEqual(self._load("resource_ids")["info"][self.two.id]["capacity"], 2)
        self.assertEqual(
            self._closed("resource_ids", self.four), [(at(1, 23), at(2, 23))]
        )

    def test_working_hours(self):
        self._worker(self.ann)
        self.assertEqual(self._load("user_id")["info"][self.ann.id]["capacity"], 2)
        self.kind.respect_working_hours = False
        self.assertEqual(self._load("user_id")["info"][self.ann.id]["capacity"], 3)

    def test_why_somebody_is_away_is_theirs(self):
        self._leave(self._worker(self.ann), at(2, 9), at(2, 11))
        data = self._load("user_id")
        self.assertNotIn("Surgery", str(data))
        self.assertEqual(
            self._closed("user_id", self.ann, "Time Off"), [(at(2, 9), at(2, 11))]
        )
        self.assertEqual(data["info"][self.ann.id]["capacity"], 0)

    def test_a_day_off_is_a_whole_day_in_a_week(self):
        """Kept as 8:00 to 17:00, while the day is closed before and after it."""
        self._leave(self._worker(self.ann), at(2, 7), at(2, 16))
        week = {"first": at(1, 0), "last": at(7, 0)}
        self.assertEqual(
            self._closed("user_id", self.ann, "Time Off", **week),
            [(at(1, 23), at(2, 23))],
        )

    def test_half_a_day_off(self):
        self._leave(self._worker(self.ann), at(2, 7), at(2, 10))
        week = {"first": at(1, 0), "last": at(7, 0)}
        self.assertEqual(
            self._closed("user_id", self.ann, "Time Off", **week),
            [(at(1, 23), at(2, 10))],
        )

    def test_busy_elsewhere(self):
        self._book()
        self.env["calendar.event"].create(
            {
                "name": "Secret",
                "start": at(2, 9),
                "stop": at(2, 10),
                "partner_ids": [Command.set(self.ann.partner_id.ids)],
            }
        )
        data = self._load("user_id")
        self.assertNotIn("Secret", str(data))
        light = [x for x in data["info"][self.ann.id]["unavailable"] if len(x) == 4]
        self.assertEqual(light, [(at(2, 9), at(2, 10), "Busy", True)])

    # How full

    def test_places_taken(self):
        self._dine(self.eight, 3)
        self._dine(self.eight, 2, partner_id=self.other.id)
        self._dine(self.eight, 4, start=at(2, 10))
        data = self._load("resource_ids", extra=["resource_hours"])
        self.assertEqual(data["info"][self.eight.id]["note"], "5 of 8 people")
        hours = sorted(r["resource_hours"] for r in data["records"])
        self.assertEqual(hours, [2 / 8, 3 / 8, 4 / 8])
        booking = self._dine(self.four, 2)
        self.assertEqual(booking.resource_hours, 1)
        booking.state = "cancelled"
        self.assertEqual(booking.resource_hours, 0)

    def test_a_class_is_one_hour(self):
        self.kind.user_capacity = 10
        bookings = self._book() | self._book(partner_id=self.other.id)
        data = self._load("user_id", extra=["person_hours"])
        self.assertEqual([r["person_hours"] for r in data["records"]], [0.5, 0.5])
        bookings[0].state = "cancelled"
        self.env.invalidate_all()
        self.assertEqual(bookings.mapped("person_hours"), [0, 1])

    def test_a_month_of_fifty_tables(self):
        """2000 bookings on 50 tables: under 2 seconds on the server."""
        tables = self.env["pan.appointment.resource"].create(
            [{"name": f"Table {i}", "capacity": 4} for i in range(50)]
        )
        self.dinner.resource_ids = tables
        self.tables.active = False
        self.kind.user_ids = users = (
            self.env["res.users"]
            .with_context(no_reset_password=True)
            .create(
                [{"name": f"P{i}", "login": f"p{i}@example.com"} for i in range(50)]
            )
        )
        importing = {"pan_appointment_import": True, "tracking_disable": True}
        vals = [
            {
                "start": at(1 + i // 50 % 30, 8 + i // 1500),
                "partner_id": self.customer.id,
                "type_id": kind.id,
                "user_id": users[i % 50].id if kind == self.kind else False,
                "places": 2,
            }
            for kind in (self.kind, self.dinner)
            for i in range(2000)
        ]
        bookings = (
            self.env["pan.appointment.booking"].with_context(**importing).create(vals)
        )
        self.env["pan.appointment.booking.line"].create(
            [
                {
                    "booking_id": booking.id,
                    "resource_id": tables[i % 50].id,
                    "capacity_reserved": 2,
                    "capacity_used": 4,
                }
                for i, booking in enumerate(bookings[2000:])
            ]
        )
        for field, who, extra in (
            ("user_id", users, ["person_hours", "resource_names"]),
            ("resource_ids", tables, ["resource_hours", "resource_names"]),
        ):
            self.env.flush_all()
            self.env.invalidate_all()
            before = time.perf_counter()
            data = self._load(
                field,
                first=at(1, 0),
                last=at(30, 0),
                domain=[(field if field == "user_id" else "line_ids", "!=", False)],
                extra=["contact_name", "type_id", "state", "places", "phone", *extra],
            )
            spent = time.perf_counter() - before
            self.assertEqual((len(data["records"]), len(data["rows"])), (2000, 50))
            self.assertLess(spent, 2)
            self.assertEqual(set(data["info"]), set(who.ids))
