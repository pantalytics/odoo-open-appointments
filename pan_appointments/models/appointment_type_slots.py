# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import timedelta

import pytz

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

    def _is_open(self, start, stop, who):
        """Whether start to stop is within the opening hours, for one of ``who``."""
        self.ensure_one()
        if self.category == "anytime":
            return True
        field = "user_ids" if self.based_on == "users" else "resource_ids"
        hours = []
        for slot in self.slot_ids.with_context(active_test=False):
            if slot[field] and not slot[field] & who:
                continue
            if self.category == "custom" and slot.slot_type == "unique":
                hours.append(slot._get_moment())
            elif self.category != "custom" and slot.slot_type == "recurring":
                day = to_local(start, self.tz).date()
                if int(slot.weekday) == day.isoweekday():
                    hours.append(
                        (
                            to_utc(at_hour(day, slot.start_hour), self.tz),
                            to_utc(at_hour(day, slot.end_hour), self.tz),
                        )
                    )
        return any(first <= start and stop <= last for first, last in merge(hours))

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
        free, chosen = [], {}
        for (begin, end), slots in moments.items():
            allowed = people
            # Hours for one person stay theirs when that person is archived
            only = [
                slot.sudo().with_context(active_test=False)[field].ids if slot else []
                for slot in slots
            ]
            if all(only):
                allowed = people.browse(
                    [i for i in people.ids if any(i in ids for ids in only)]
                )
            ids = check(allowed, agenda, begin, end, places, chosen)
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
        bookings = {
            b.event_id: b
            for b in self.env["pan.appointment.booking"]
            .sudo()
            .search(
                [
                    ("event_id", "in", attendees.event_id.ids),
                    ("state", "!=", "cancelled"),
                ]
            )
        }
        for attendee in attendees:
            event, person = attendee.event_id, by_partner[attendee.partner_id.id]
            booking = bookings.get(event)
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
            everywhere = person.resource_ids.filtered("active")
            resource = (
                everywhere.filtered(lambda r: r.company_id == company) or everywhere
            )[:1]
            # Off in another company is off
            away[person.id] += (everywhere - resource)._get_own_leaves(start, stop)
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

    def _get_free_people(self, people, agenda, start, stop, places, _chosen=None):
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

    def _get_places_left(self, resources, agenda, start, stop):
        """How many places each has. Without counting people it is taken as a whole, or not."""
        left = {}
        for resource in resources:
            closed, uses = agenda[resource.id]
            count = resource._get_left(uses, start, stop)
            if overlaps(closed, start, stop) or (
                not self.manage_capacity and count < resource.capacity
            ):
                count = 0
            left[resource.id] = count
        return left

    def _get_free_resources(self, resources, agenda, start, stop, places, chosen=None):
        """``chosen`` remembers what was given for the same places left: most moments of a month are alike."""
        left = self._get_places_left(resources, agenda, start, stop)
        wanted = places if self.manage_capacity else 1
        if self.assign != "auto":
            return [i for i, count in left.items() if count >= wanted]
        chosen = {} if chosen is None else chosen
        key = tuple(left.items())
        if key not in chosen:
            if "linked" not in chosen:
                chosen["linked"] = resources._get_groups()
            chosen[key] = resources._choose(left, wanted, chosen["linked"]).ids
        return chosen[key]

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
            if calendar.flexible_hours:
                # So many hours a week, at no fixed time: only what is closed
                intervals = calendar._leave_intervals_batch(
                    first, last, resource.resource_id
                )[resource.resource_id.id]
                closed[resource.id] = merge(
                    (naive(i[0]), naive(i[1])) for i in intervals
                )
                continue
            if calendar:
                # On the clock of the hours. A resource has one of its own that nobody sees or chose
                intervals = calendar._work_intervals_batch(
                    first, last, resource.resource_id, tz=pytz.timezone(calendar.tz)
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

    def _get_groups(self):
        """For each what it can be combined with, itself included."""
        groups = {}
        for resource in self:
            if resource.id not in groups:
                group = resource._get_linked()
                groups.update(dict.fromkeys(group.ids, set(group.ids)))
        return groups

    def _choose(self, left, places, groups=None):
        """What to give a customer for ``places``: the smallest that fits, or the fewest that can be combined."""
        rank = {r.id: (r.sequence, r.id) for r in self if left.get(r.id)}
        fitting = [i for i in rank if left[i] >= places]
        if fitting:
            # One that is shared already first, so that others stay whole
            return self.browse(min(fitting, key=lambda i: (left[i], rank[i])))
        groups = self._get_groups() if groups is None else groups
        best = None
        for first in rank:
            group = sorted(
                (i for i in rank if i in groups[first] and i != first),
                key=lambda i: (-left[i], rank[i]),
            )
            if left[first] + sum(left[i] for i in group) < places:
                continue
            chosen, count = [first], left[first]
            while count < places:
                # The smallest that is enough, or else the largest
                enough = [i for i in group if left[i] >= places - count]
                other = (
                    min(enough, key=lambda i: (left[i], rank[i]))
                    if enough
                    else group[0]
                )
                group.remove(other)
                chosen.append(other)
                count += left[other]
            if best is None or (len(chosen), count) < best[0]:
                best = ((len(chosen), count), chosen)
        return self.browse(best[1] if best else [])


class ResourceResource(models.Model):
    _inherit = "resource.resource"

    def _get_own_leaves(self, start, stop):
        """Time off of these resources themselves, not the closing days of their company."""
        leaves = (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search(
                [
                    ("resource_id", "in", self.ids),
                    ("time_type", "=", "leave"),
                    ("date_from", "<", stop),
                    ("date_to", ">", start),
                ]
            )
            if self
            else []
        )
        return [(x.date_from, x.date_to) for x in leaves]
