# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import MailCase, at
from odoo.fields import Command, Datetime

START, STOP = "start", "stop"


def period(first, last):
    """From midnight to midnight in Brussels, in March before the clock changes."""
    days = {"first_day": first.date(), "last_day": last.date()}
    return {
        "start": Datetime.to_string(first.replace(hour=23) - DAY),
        "stop": Datetime.to_string(last.replace(hour=23)),
        **{name: str(day) for name, day in days.items()},
    }


DAY = at(2, 0) - at(1, 0)


class TimelineCase(MailCase):
    """On top of MailCase: tables of 2, 4 and 8 people, a receptionist and a manager."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Demo data has appointments of its own, with their people on the timeline.
        (cls.env["pan.appointment.type"].search([]) - cls.kind).active = False
        cls.env["pan.appointment.resource"].search([]).active = False
        cls.desk = cls._user("desk", "pan_appointments.group_user")
        cls.boss = cls._user("boss", "pan_appointments.group_manager")
        cls.two = cls._resource("Two", capacity=2, sequence=1)
        cls.four = cls._resource("Four", capacity=4, sequence=2)
        cls.eight = cls._resource("Eight", capacity=8, sequence=3, shareable=True)
        cls.tables = cls.two | cls.four | cls.eight
        cls.dinner = cls._type(
            name="Dinner",
            based_on="resources",
            manage_capacity=True,
            user_ids=[Command.clear()],
            resource_ids=[Command.set(cls.tables.ids)],
        )

    def _load(self, field, user=None, first=None, last=None, domain=(), extra=()):
        Booking = self.env["pan.appointment.booking"].with_user(user or self.desk)
        first = first or at(2, 0)
        return Booking.pan_gantt_load(
            list(domain),
            [field, *extra],
            START,
            STOP,
            [field],
            period(first, last or first),
        )

    def _rows(self, *args, **kwargs):
        return [row["name"] for row in self._load(*args, **kwargs)["rows"]]

    def _drag(self, booking, vals, user=None, seen=None):
        """As the screen does: what it showed goes along."""
        seen = seen or self._seen(booking)
        return booking.with_user(user or self.desk).pan_gantt_write(vals, seen)

    def _seen(self, booking):
        return {
            "start": Datetime.to_string(booking.start),
            "stop": Datetime.to_string(booking.stop),
            "user_id": booking.user_id.id,
            "resource_ids": booking.resource_ids.ids,
            "type_id": booking.type_id.id,
        }

    def _dine(self, tables, places=2, start=None, **vals):
        return self._book(
            self.dinner,
            start,
            places=places,
            resource_ids=[Command.set(tables.ids)],
            **vals,
        )
