# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import timedelta

from odoo import models
from odoo.addons.pan_appointments.tools import (
    at_hour,
    day_start,
    invert,
    merge,
    to_local,
    to_utc,
)


class AppointmentType(models.Model):
    """When people and resources can be booked at all, whatever is booked by now: what the timeline leaves white."""

    _inherit = "pan.appointment.type"

    def _get_opening(self, start, stop, ids):
        """The opening hours between start and stop: ``{id: [(start, stop)]}``, of people or of resources."""
        self.ensure_one()
        if self.category == "anytime":
            return {i: [(start, stop)] for i in ids}
        first, last = start, stop
        if self.category == "punctual":
            first = max(start, self.start_datetime)
            last = min(stop, self.end_datetime)
        days = []
        day = to_local(first, self.tz).date()
        while first < last and day_start(day, self.tz) < last:
            days.append(day)
            day += timedelta(days=1)
        field = "user_ids" if self.based_on == "users" else "resource_ids"
        hours = defaultdict(list)
        for slot in self.slot_ids.with_context(active_test=False):
            if (slot.slot_type == "unique") != (self.category == "custom"):
                continue
            if slot.slot_type == "unique":
                moments = [slot._get_moment()]
            else:
                moments = [
                    (
                        to_utc(at_hour(day, slot.start_hour), self.tz),
                        to_utc(at_hour(day, slot.end_hour), self.tz),
                    )
                    for day in days
                    if day.isoweekday() == int(slot.weekday)
                ]
            moments = [(max(a, first), min(b, last)) for a, b in moments]
            for i in slot[field].ids or ids:
                hours[i] += moments
        return {i: merge(hours[i]) for i in ids}

    def _get_people_open(self, people, start, stop):
        """When customers could get these people: the opening hours of their types, their working hours where the type
        looks at them, and no time off.

        :return: ``{id: [(start, stop)]}`` and the ids of who has no hours at all, so that a total says nothing
        """
        Type = self.sudo()
        kinds = Type.search(
            [("based_on", "=", "users"), ("user_ids", "in", people.ids)]
        )
        companies = [*self.env.companies.ids, False]
        kinds = kinds.filtered(lambda t: t.company_id.id in companies)
        away = {}

        def get_away(kind, by_hours):
            """Working hours take time to work out: once for every company, not for every type."""
            company = kind._get_company()
            if (company, by_hours) not in away:
                probe = Type.new(
                    {
                        "category": "recurring",
                        "company_id": company.id,
                        "respect_working_hours": by_hours,
                    }
                )
                found = defaultdict(list)
                probe._add_working_time(found, people.sudo(), start, stop)
                away[company, by_hours] = found
            return away[company, by_hours]

        opened, limited = defaultdict(list), set()
        for kind in kinds:
            by_hours = kind.respect_working_hours or kind.category == "anytime"
            off = get_away(kind, by_hours)
            mine = [i for i in kind.user_ids.ids if i in people.ids]
            for i, hours in kind._get_opening(start, stop, mine).items():
                opened[i] += self._without(hours, off[i], start, stop)
                if kind.category != "anytime":
                    limited.add(i)
        rest = people.filtered(lambda p: p not in kinds.user_ids)
        if rest:
            off = get_away(Type, True)
            for person in rest:
                opened[person.id] = self._without(
                    [(start, stop)], off[person.id], start, stop
                )
        limited |= {p.id for p in people.sudo() if p.resource_ids.calendar_id}
        endless = set(people.ids) - limited
        return {i: merge(opened[i]) for i in people.ids}, endless

    def _get_resources_open(self, resources, start, stop):
        """The same for rooms and tables: the opening hours of their types, and not closed."""
        kinds = self.sudo().search(
            [("based_on", "=", "resources"), ("resource_ids", "in", resources.ids)]
        )
        companies = [*self.env.companies.ids, False]
        kinds = kinds.filtered(lambda t: t.company_id.id in companies)
        closed = resources._get_closed(start, stop)
        opened, limited = defaultdict(list), set()
        for kind in kinds:
            mine = [i for i in kind.resource_ids.ids if i in closed]
            for i, hours in kind._get_opening(start, stop, mine).items():
                opened[i] += hours
                if kind.category != "anytime":
                    limited.add(i)
        limited |= set(resources.sudo().filtered("resource_calendar_id").ids)
        endless = set(resources.ids) - limited
        result = {
            i: self._without(
                opened[i] if i in opened else [(start, stop)], closed[i], start, stop
            )
            for i in resources.ids
        }
        return result, endless

    def _without(self, hours, away, start, stop):
        """What is left of ``hours`` between start and stop."""
        return invert(merge([*invert(merge(hours), start, stop), *away]), start, stop)
