# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.fields import Domain

from ..tools import overlaps
from .booking import HOLDING, OPEN, RAW


class SlotTaken(UserError):
    """The time a customer chose is not free, or not any more."""


class AppointmentBooking(models.Model):
    """Never the same person or resource twice: every way to book or to move ends in ``_check_free``."""

    _inherit = "pan.appointment.booking"

    def _get_refusal(self, text):
        """The pages offer another time after a SlotTaken. Odoo's own screens show only a plain UserError."""
        online = self.env.context.get("pan_online")
        return SlotTaken(text) if online else UserError(text)

    @api.depends("type_id", "start", "stop", "user_id", "resource_ids", "places")
    def _compute_warning(self):
        """What a customer could not book and a colleague can: told to who plans, not refused."""
        for booking in self:
            lines = []
            if booking.type_id and booking.start and booking.stop:
                lines = booking._get_warnings()
            booking.warning = "\n".join(lines) or False

    def _get_warnings(self):
        self.ensure_one()
        _ = self.env._
        kind, start, stop = self.type_id.sudo(), self.start, self.stop
        person, resources = self.user_id, self.resource_ids._origin.sudo()
        if person:
            agenda = kind._get_people_agenda(person, start, stop, self._origin)
            busy = agenda[person.id][0]
            if any(first < stop and last > start for first, last in busy or []):
                yield _("%s has something else at this time.", person.name)
        for resource in resources:
            if overlaps(resource._get_closed(start, stop)[resource.id], start, stop):
                yield _("%s is closed at this time.", resource.name)
        room = sum(resources.mapped("capacity"))
        if resources and kind.manage_capacity and self.places > room:
            yield _("There is room for %s people.", room)
        if person and kind.manage_capacity and self.places > kind.user_capacity:
            yield _("There is room for %s people.", kind.user_capacity)
        if not kind._is_open(start, stop, person if person else resources):
            yield _("Outside the opening hours.")

    def _get_holding_domain(self, states=HOLDING):
        """Which bookings count as taken. A module with one more state that keeps the time for a while adds it here."""
        return Domain("state", "in", states)

    def _holds_time(self):
        """The same for one booking."""
        self.ensure_one()
        return self.state in HOLDING

    def _get_holding(self, start, stop, booking, domain):
        """The bookings that keep their time between start and stop, but for ``booking``."""
        return self.search(
            Domain(domain)
            & self._get_holding_domain()
            & Domain("start", "<", stop)
            & Domain("stop", ">", start)
            & Domain("id", "not in", booking.ids if booking else [])
        )

    def _set_lines(self, resources):
        """Divide the people over the resources. One that is not shared is taken as a whole."""
        self.ensure_one()
        kind = self.type_id
        todo, lines = self.places if kind.manage_capacity else 1, []
        uses = {}
        if resources and self.start and self.stop:
            uses = kind._get_resource_agenda(
                resources, self.start, self.stop, self._origin
            )
        for resource in resources:
            left = resource._get_left(
                uses.get(resource.id, ([], []))[1], self.start, self.stop
            )
            part = min(left or resource.capacity, max(todo, 0))
            todo -= part
            whole = not (resource.shareable and kind.manage_capacity)
            lines.append((resource, part, resource.capacity if whole else part))
        if lines and todo > 0:
            # More people than there is room for: who books by hand may, a customer online never gets here
            resource, part, used = lines[-1]
            whole = not (resource.shareable and kind.manage_capacity)
            lines[-1] = (resource, part + todo, used if whole else used + todo)
        self.sudo().with_context(pan_raw=RAW).line_ids = [fields.Command.clear()] + [
            fields.Command.create(
                {
                    "resource_id": resource.id,
                    "capacity_reserved": part,
                    "capacity_used": used,
                }
            )
            for resource, part, used in lines
        ]

    def _complete(self):
        """Somebody or something for a booking made without."""
        self.ensure_one()
        kind = self.type_id
        if not self._holds_time():
            return
        if kind.based_on == "users" and not self.user_id:
            people = kind._get_people()
            agenda = kind._get_people_agenda(people, self.start, self.stop, self)
            ids = kind._get_free_people(
                people, agenda, self.start, self.stop, self.places
            )
            if not ids and self.stop <= fields.Datetime.now():
                # Over already: it is put in afterwards
                ids = people.ids[:1]
            if not ids:
                raise self._get_refusal(self.env._("Nobody is free at that time."))
            self.user_id = kind._pick_person(ids, self.start)
        elif kind.based_on == "resources" and not self.line_ids:
            resources = kind._get_resources()
            agenda = kind._get_resource_agenda(resources, self.start, self.stop, self)
            left = kind._get_places_left(resources, agenda, self.start, self.stop)
            chosen = resources._choose(left, self.places if kind.manage_capacity else 1)
            if not chosen:
                raise self._get_refusal(self.env._("Nothing is free at that time."))
            self._set_lines(chosen)

    def _check_free(self):
        """Lock who and what is booked, then look whether somebody else has it."""
        self.ensure_one()
        now = fields.Datetime.now()
        if self.stop <= now:
            return
        self.env.flush_all()
        keys = [f"resource-{i}" for i in self.sudo().line_ids.resource_id.ids]
        if self.user_id:
            keys.append(f"user-{self.user_id.id}")
        self.env["pan.appointment.lock"].sudo()._take(keys)
        mine = self.sudo()
        kind = mine.type_id
        others = mine._get_holding(
            mine.start,
            mine.stop,
            mine,
            Domain("user_id", "=", mine.user_id.id or -1)
            | Domain("line_ids.resource_id", "in", mine.line_ids.resource_id.ids),
        )
        if mine.user_id:
            taken = [
                (o.start, o.stop, o.type_id.id, o.places)
                for o in others
                if o.user_id == mine.user_id
            ]
            if taken and not kind._has_places(
                taken, mine.start, mine.stop, mine.places
            ):
                here = (mine.start, mine.stop, kind.id)
                if kind.user_capacity > 1 and all(t[:3] == here for t in taken):
                    left = kind.user_capacity - sum(t[3] for t in taken)
                    raise self._get_refusal(
                        self.env._(
                            "%(type)s has %(count)s places left at that time.",
                            type=kind.name,
                            count=max(left, 0),
                        )
                    )
                raise self._get_refusal(
                    self.env._(
                        "%s has another appointment at that time.", mine.user_id.name
                    )
                )
        for line in mine.line_ids:
            resource = line.resource_id
            uses = [
                (x.booking_id.start, x.booking_id.stop, x.capacity_used)
                for x in others.line_ids
                if x.resource_id == resource
            ]
            left = resource._get_left(uses, mine.start, mine.stop)
            if not uses and resource.shareable and line.capacity_used > left:
                raise self._get_refusal(
                    self.env._(
                        "%(resource)s has room for %(count)s people.",
                        resource=resource.name,
                        count=resource.capacity,
                    )
                )
            if uses and line.capacity_used > left:
                raise self._get_refusal(
                    self.env._("%s is taken at that time.", resource.name)
                )

    # What a customer does online

    def _can_change(self):
        """Whether the customer may still move or cancel it."""
        self.ensure_one()
        limit = self.start - timedelta(hours=self.type_id.min_cancellation_hours)
        return self.state in OPEN and fields.Datetime.now() < limit

    def _find_free(self, kind, start, who, places, booking=None):
        """``(stop, ids)`` for the time a customer chose, or SlotTaken."""
        chosen = who if who and kind.assign != "auto" else None
        allowed = who if who is not None else None
        free = kind._get_free(
            start, start + timedelta(minutes=1), allowed, places, booking
        )
        free = [f for f in free if f[0] == start]
        if not free:
            raise SlotTaken(self.env._("This time is not free any more."))
        _start, stop, ids = free[0]
        if kind.assign != "auto" and (chosen is None or len(chosen) != 1):
            # Without a choice, the first that is free
            ids = ids[:1]
        return stop, ids

    def _get_who_values(self, kind, start, ids, current=None):
        if kind.based_on == "users":
            if current and current.id in ids:
                return {"user_id": current.id}
            person = (
                kind._pick_person(ids, start)
                if len(ids) > 1
                else self.env["res.users"].browse(ids)
            )
            return {"user_id": person.id}
        return {"resource_ids": [fields.Command.set(ids)]}

    def _get_online_values(self, kind, start, stop, places, values):
        """The state a booking by a customer starts in. A module that asks more of them first changes it here."""
        manual = kind._needs_confirmation(start, stop, places)
        return {**values, "state": "request" if manual else "booked"}

    def _book_online(self, kind, start, who, places, values):
        """A booking by a customer. Raises SlotTaken when the time is not free."""
        self = self.sudo()
        stop, ids = self._find_free(kind, start, who, places)
        return self.create(
            {
                **self._get_online_values(kind, start, stop, places, values),
                "type_id": kind.id,
                "start": start,
                "stop": stop,
                "places": places,
                **self._get_who_values(kind, start, ids),
            }
        )

    def _move_online(self, start, who):
        """Another time for the same appointment. It stays with the same person when they are free."""
        self = self.sudo()
        self.ensure_one()
        kind = self.type_id
        stop, ids = self._find_free(kind, start, who, self.places, self)
        values = self._get_who_values(kind, start, ids, self.user_id)
        chose = kind.assign != "auto" and who is not None and len(who) == 1
        same = values.get("user_id", self.user_id.id) == self.user_id.id and (
            kind.based_on == "users"
            or not chose
            or ids == self.line_ids.resource_id.ids
        )
        if same and (start, stop) == (self.start, self.stop):
            return
        manual = kind._needs_confirmation(start, stop, self.places, self)
        self.write(
            {
                "start": start,
                "stop": stop,
                "state": "request" if manual else "booked",
                "move_count": self.move_count + 1,
                **values,
            }
        )
