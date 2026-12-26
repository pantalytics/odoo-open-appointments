# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import timedelta

from odoo import fields, models

from ..tools import (
    at_hour,
    aware,
    day_start,
    exists,
    invert,
    merge,
    naive,
    overlaps,
    peak,
    to_local,
    to_utc,
)


class AppointmentType(models.Model):
    """Which times are free. The pages show what this says, and booking asks it again."""

    _inherit = "pan.appointment.type"

    def _get_people(self):
        return self.sudo().user_ids.filtered("active")

    def _get_resources(self):
        return self.sudo().resource_ids.filtered("active")

    def _get_window(self):
        """The first and last moment that can be booked now."""
        self.ensure_one()
        now = fields.Datetime.now()
        first = now + timedelta(hours=self.min_schedule_hours)
        last_day = to_local(now, self.tz).date() + timedelta(
            days=self.max_schedule_days + 1
        )
        last = day_start(last_day, self.tz)
        if self.category == "punctual":
            first = max(first, self.start_datetime)
            last = min(last, self.end_datetime)
        elif self.category == "custom":
            # The times are chosen one by one: how far ahead says nothing about them
            last = max([last, *(s._get_moment()[1] for s in self.slot_ids)])
        return first, last

    def _get_moments(self, start, stop):
        """Every time the opening hours offer from start to stop: ``{(start, stop): [slot, ...]}``."""
        self.ensure_one()
        moments = defaultdict(list)
        if self.category == "custom":
            for slot in self.slot_ids.filtered(lambda s: s.slot_type == "unique"):
                first, last = slot._get_moment()
                if start <= first < stop:
                    moments[first, last].append(slot)
            return dict(sorted(moments.items()))
        length = timedelta(minutes=round(self.duration * 60))
        step = timedelta(minutes=max(round(self.interval * 60), 5))
        per_day = defaultdict(list)
        if self.category == "anytime":
            for day in range(1, 8):
                per_day[day].append((0.0, 24.0, None))
        else:
            for slot in self.slot_ids.filtered(lambda s: s.slot_type == "recurring"):
                per_day[int(slot.weekday)].append(
                    (slot.start_hour, slot.end_hour, slot)
                )
        day = to_local(start, self.tz).date()
        while day_start(day, self.tz) < stop:
            for first_hour, last_hour, slot in per_day[day.isoweekday()]:
                wall, closing = at_hour(day, first_hour), at_hour(day, last_hour)
                while wall + length <= closing:
                    if exists(wall, self.tz):
                        moment = to_utc(wall, self.tz)
                        if start <= moment < stop:
                            moments[moment, moment + length].append(slot)
                    wall += step
            day += timedelta(days=1)
        return dict(sorted(moments.items()))

    def _get_free(self, start, stop, who=None, places=1, booking=None):
        """The times from start to stop somebody can book, with who or what is free then.

        :param who: only these people or resources, as the type is based on
        :param booking: the one that moves, which is not in its own way
        :return: ``[(start, stop, ids)]``. Ids of users, or of resources; together they hold ``places`` when the
            type assigns resources by itself, each alone otherwise.
        """
        self.ensure_one()
        first, last = self._get_window()
        start, stop = max(start, first), min(stop, last)
        moments = self._get_moments(start, stop) if start < stop else {}
        moments = {
            m: slots
            for m, slots in moments.items()
            if m[1] <= last or self.category != "punctual"
        }
        if not moments:
            return []
        begin = min(m[0] for m in moments)
        end = max(m[1] for m in moments)
        if self.based_on == "users":
            people = self._get_people()
            people = people & who if who is not None else people
            agenda = self._get_people_agenda(people, begin, end, booking)
            check = self._get_free_people
        else:
            people = self._get_resources()
            people = people & who if who is not None else people
            agenda = self._get_resource_agenda(people, begin, end, booking)
            check = self._get_free_resources
        field = "user_ids" if self.based_on == "users" else "resource_ids"
        free = []
        for (begin, end), slots in moments.items():
            allowed = people
            if all(slot and slot[field] for slot in slots):
                only = self.env[people._name].browse(
                    {i for slot in slots for i in slot.sudo()[field].ids}
                )
                allowed = people & only
            ids = check(allowed, agenda, begin, end, places)
            if ids:
                free.append((begin, end, ids))
        return free

    # People

    def _get_people_agenda(self, people, start, stop, booking=None):
        """For each person what keeps them away, and the bookings they have."""
        people = people.sudo()
        away = defaultdict(list)
        self._add_calendar(away, people, start, stop)
        self._add_working_time(away, people, start, stop)
        bookings = defaultdict(list)
        taken = (
            self.env["pan.appointment.booking"]
            .sudo()
            ._get_holding(start, stop, booking, [("user_id", "in", people.ids)])
        )
        for one in taken:
            bookings[one.user_id.id].append(
                (one.start, one.stop, one.type_id.id, one.places)
            )
        return {p.id: (merge(away[p.id]), bookings[p.id]) for p in people}

    def _add_calendar(self, away, people, start, stop):
        """Meetings in the calendar of Odoo that show as busy and were not declined.

        Bookings of the person count elsewhere, by their places. One where the person is the customer only counts
        after they said yes: a visitor who types their address cannot block their day.
        """
        by_partner = {p.partner_id.id: p for p in people}
        attendees = (
            self.env["calendar.attendee"]
            .sudo()
            .search(
                [
                    ("partner_id", "in", list(by_partner)),
                    ("state", "!=", "declined"),
                    ("event_id.active", "=", True),
                    ("event_id.show_as", "=", "busy"),
                    ("event_id.start", "<", stop + timedelta(days=1)),
                    ("event_id.stop", ">", start - timedelta(days=1)),
                ]
            )
        )
        for attendee in attendees:
            event, person = attendee.event_id, by_partner[attendee.partner_id.id]
            booking = event.pan_booking_ids.filtered(lambda b: b.state != "cancelled")[
                :1
            ]
            if booking and (booking.user_id == person or attendee.state != "accepted"):
                continue
            if event.allday:
                tz = person.tz or self.tz
                away[person.id].append(
                    (
                        day_start(event.start_date, tz),
                        day_start(event.stop_date + timedelta(days=1), tz),
                    )
                )
            else:
                away[person.id].append((event.start, event.stop))

    def _add_working_time(self, away, people, start, stop):
        """Time off and closing days always, the hours somebody does not work when the type says so."""
        company = self._get_company()
        first, last = aware(start), aware(stop)
        for person in people:
            resource = person.resource_ids.filtered("active")
            resource = (
                resource.filtered(lambda r: r.company_id == company) or resource
            )[:1]
            calendar = resource.calendar_id or company.resource_calendar_id
            if not calendar:
                continue
            leaves = calendar._leave_intervals_batch(first, last, resource or None)
            away[person.id] += [(naive(i[0]), naive(i[1])) for i in leaves[resource.id]]
            if resource.calendar_id and (
                self.respect_working_hours or self.category == "anytime"
            ):
                if calendar.flexible_hours:
                    continue
                work, _calendars = resource._get_valid_work_intervals(
                    first, last, compute_leaves=False
                )
                hours = merge((naive(i[0]), naive(i[1])) for i in work[resource.id])
                away[person.id] += invert(hours, start, stop)

    def _get_free_people(self, people, agenda, start, stop, places):
        return [
            p.id
            for p in people
            if not overlaps(agenda[p.id][0], start, stop)
            and self._has_places(agenda[p.id][1], start, stop, places)
        ]

    def _has_places(self, bookings, start, stop, places):
        """Whether ``places`` fit with a person: a group has one start, anything else in that time is in the way."""
        if places > self.user_capacity:
            return False
        taken = 0
        for first, last, kind, count in bookings:
            if first < stop and last > start:
                if (first, last, kind) != (start, stop, self.id):
                    return False
                taken += count
        return taken + places <= self.user_capacity

    # Resources

    def _get_resource_agenda(self, resources, start, stop, booking=None):
        """For each resource when it is closed, and what is in use of it."""
        resources = resources.sudo()
        closed = resources._get_closed(start, stop)
        uses = defaultdict(list)
        taken = (
            self.env["pan.appointment.booking"]
            .sudo()
            ._get_holding(
                start, stop, booking, [("line_ids.resource_id", "in", resources.ids)]
            )
        )
        for line in taken.line_ids:
            uses[line.resource_id.id].append(
                (line.booking_id.start, line.booking_id.stop, line.capacity_used)
            )
        return {r.id: (closed[r.id], uses[r.id]) for r in resources}

    def _get_free_resources(self, resources, agenda, start, stop, places):
        left = {
            r.id: 0
            if overlaps(agenda[r.id][0], start, stop)
            else r._get_left(agenda[r.id][1], start, stop)
            for r in resources
        }
        wanted = places if self.manage_capacity else 1
        if self.assign == "auto":
            return [r.id for r in resources._choose(left, wanted)]
        return [r.id for r in resources if left[r.id] >= wanted]

    def _pick_person(self, ids, start):
        """Who has the fewest bookings in that week, so that everybody gets their part."""
        week = to_local(start, self.tz)
        monday = day_start(week.date() - timedelta(days=week.weekday()), self.tz)
        counts = dict(
            self.env["pan.appointment.booking"]
            .sudo()
            ._read_group(
                [
                    ("user_id", "in", ids),
                    ("start", ">=", monday),
                    ("start", "<", monday + timedelta(days=7)),
                    ("state", "!=", "cancelled"),
                ],
                ["user_id"],
                ["__count"],
            )
        )
        people = self.env["res.users"].sudo().browse(ids)
        return min(people, key=lambda p: counts.get(p, 0))

    def _needs_confirmation(self, start, stop, places, booking=None):
        """Whether somebody confirms by hand: always, or once so much of the resources would be taken."""
        self.ensure_one()
        if not self.auto_confirm:
            return True
        if self.based_on != "resources" or self.manual_above >= 1:
            return False
        resources = self._get_resources()
        total = sum(resources.mapped("capacity"))
        agenda = self._get_resource_agenda(resources, start, stop, booking)
        left = sum(r._get_left(agenda[r.id][1], start, stop) for r in resources)
        return total - left + places > total * self.manual_above

    def _get_first_free(self, after, who=None, places=1, booking=None):
        """The first free time after a moment, looked for a month at a time."""
        last = self._get_window()[1]
        while after < last:
            until = min(after + timedelta(days=31), last)
            free = self._get_free(after, until, who, places, booking)
            if free:
                return free[0][0]
            after = until
        return None


class AppointmentResource(models.Model):
    _inherit = "pan.appointment.resource"

    def _get_closed(self, start, stop):
        """When each is not there: outside its working hours, and closed by somebody."""
        first, last = aware(start), aware(stop)
        closed = {}
        for resource in self.sudo():
            calendar = resource.resource_id.calendar_id
            if calendar:
                intervals = calendar._work_intervals_batch(
                    first, last, resource.resource_id
                )[resource.resource_id.id]
                hours = merge((naive(i[0]), naive(i[1])) for i in intervals)
                closed[resource.id] = invert(hours, start, stop)
                continue
            # Without working hours: only what somebody closed, for this one or for the whole company
            leaves = self.env["resource.calendar.leaves"].sudo().search(
                [
                    ("date_from", "<", stop),
                    ("date_to", ">", start),
                    ("time_type", "=", "leave"),
                    "|",
                    ("resource_id", "=", resource.resource_id.id),
                    "&",
                    ("resource_id", "=", False),
                    "&",
                    ("calendar_id", "in", [False, resource.company_id.resource_calendar_id.id]),
                    ("company_id", "in", [False, resource.company_id.id]),
                ]
            )  # fmt: skip
            closed[resource.id] = merge((x.date_from, x.date_to) for x in leaves)
        return closed

    def _get_left(self, uses, start, stop):
        """How many places are left from start to stop."""
        self.ensure_one()
        used = peak(uses, start, stop)
        if used and not self.shareable:
            return 0
        return max(self.capacity - used, 0)

    def _choose(self, left, places):
        """What to give a customer for ``places``: the smallest that fits, or the fewest that can be combined."""
        fitting = self.filtered(lambda r: left.get(r.id, 0) >= places)
        if fitting:
            # One that is shared already first, so that others stay whole
            return min(fitting, key=lambda r: (left[r.id], r.sequence, r.id))
        best = None
        for first in self.filtered(lambda r: left.get(r.id, 0)):
            group = (first._get_linked() & self) - first
            chosen, count = first, left[first.id]
            for other in group.sorted(lambda r: (-left.get(r.id, 0), r.sequence, r.id)):
                if count >= places:
                    break
                missing = places - count
                enough = group.filtered(
                    lambda r: r not in chosen and left.get(r.id, 0) >= missing
                )
                if enough:
                    other = min(enough, key=lambda r: (left[r.id], r.sequence, r.id))
                if other in chosen or not left.get(other.id):
                    continue
                chosen |= other
                count += left[other.id]
            if count >= places:
                score = (len(chosen), count)
                if best is None or score < best[0]:
                    best = (score, chosen)
        return best[1] if best else self.browse()
