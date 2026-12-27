# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from collections import defaultdict
from datetime import timedelta

from odoo import api, fields, models
from odoo.addons.pan_appointments.models.booking import HOLDING, OPEN
from odoo.addons.pan_appointments.tools import (
    day_start,
    invert,
    merge,
    peak,
    to_local,
)
from odoo.exceptions import UserError
from odoo.fields import Domain

ROWS = ("user_id", "resource_ids")


def get_hours(intervals):
    return sum((b - a).total_seconds() for a, b in intervals) / 3600


class AppointmentBooking(models.Model):
    """The timeline changes a booking by its own ``write``: the check, the meeting and the mails are those of the form."""

    _inherit = "pan.appointment.booking"

    person_hours = fields.Float(
        "Hours of the Person",
        compute="_compute_person_hours",
        export_string_translation=False,
    )
    resource_hours = fields.Float(
        "Hours of the Resources",
        compute="_compute_resource_hours",
        export_string_translation=False,
    )
    resource_names = fields.Char(
        "Names of the Resources",
        compute="_compute_resource_names",
        export_string_translation=False,
    )

    @api.depends("start", "stop", "user_id", "type_id", "state")
    def _compute_person_hours(self):
        """What it takes of the day of the person: a class of ten bookings is one hour, not ten."""
        groups = self.filtered(
            lambda b: b.type_id.user_capacity > 1 and b.user_id and b.start
        )
        together = defaultdict(int)
        if groups:
            others = self.search_fetch(
                [
                    ("user_id", "in", groups.user_id.ids),
                    ("type_id", "in", groups.type_id.ids),
                    ("state", "in", HOLDING),
                    ("start", ">=", min(groups.mapped("start"))),
                    ("start", "<=", max(groups.mapped("start"))),
                ],
                ["user_id", "type_id", "start", "stop"],
            )
            for b in others:
                together[b.user_id, b.type_id, b.start, b.stop] += 1
        for b in self:
            count = together[b.user_id, b.type_id, b.start, b.stop] or 1
            b.person_hours = b.duration / count if b.state in HOLDING else 0

    @api.depends("start", "stop", "state", "line_ids.capacity_used")
    def _compute_resource_hours(self):
        """Half of the places of a room is half of its hours."""
        for b in self:
            lines = b.line_ids if b.state in HOLDING else b.line_ids.browse()
            room = sum(lines.resource_id.mapped("capacity"))
            used = sum(lines.mapped("capacity_used"))
            b.resource_hours = b.duration * min(used / room, 1) if room else 0

    @api.depends("line_ids.resource_id.name")
    def _compute_resource_names(self):
        for b in self:
            b.resource_names = ", ".join(b.resource_ids.mapped("name"))

    # A new one from an empty spot

    @api.model
    def default_get(self, fields_list):
        """The type when there is one that fits the row, and then the first opening hour of a day that was pointed at."""
        values = super().default_get(fields_list)
        scale = self.env.context.get("pan_gantt_scale")
        if not scale or "type_id" not in fields_list or values.get("type_id"):
            return values
        who, kinds = self._get_timeline_kinds(values)
        if len(kinds) != 1:
            return values
        values["type_id"] = kinds.id
        if scale != "day" and values.get("start") and not values.get("stop"):
            start = fields.Datetime.to_datetime(values["start"])
            values["start"] = self._get_timeline_start(kinds, who, start)
        return values

    def _get_timeline_kinds(self, values):
        """Who or what the row is of, and the types to book it with."""
        Type = self.env["pan.appointment.type"]
        if user_id := values.get("user_id"):
            who = self.env["res.users"].browse(user_id)
            return who, Type.search(
                [("based_on", "=", "users"), ("user_ids", "in", who.ids)]
            )
        field = self._fields["resource_ids"]
        ids = field.convert_to_cache(values.get("resource_ids") or [], self.new())
        who = self.env["pan.appointment.resource"].browse(ids)
        if not who:
            return who, Type
        return who, Type.search(
            [("based_on", "=", "resources"), ("resource_ids", "in", who.ids)]
        )

    def _get_timeline_start(self, kind, who, start):
        tz = self.env.user.tz or "UTC"
        midnight = day_start(to_local(start, tz).date(), tz)
        stop = midnight + timedelta(days=1)
        hours = merge(
            i for x in kind._get_opening(midnight, stop, who.ids).values() for i in x
        )
        if any(first <= start < last for first, last in hours):
            return start
        return next((first for first, _last in hours if first > start), start)

    @api.onchange("type_id")
    def _onchange_type_timeline(self):
        """The table of the row does not stay behind, out of sight, on an appointment with a person."""
        if self.env.context.get("pan_gantt_scale") and self.based_on == "users":
            self.resource_ids = False

    # What the view asks

    @api.model
    @api.readonly
    def pan_gantt_load(self, *args, **kwargs):
        """A table that is archived keeps the row of its bookings."""
        return super(
            AppointmentBooking, self.with_context(active_test=False)
        ).pan_gantt_load(*args, **kwargs)

    def _pan_gantt_check_seen(self, seen):
        """Cancelled or attended meanwhile, at the same time as before: nothing to move any more."""
        super(
            AppointmentBooking, self.with_context(active_test=False)
        )._pan_gantt_check_seen(seen)
        if any(b.state not in OPEN for b in self):
            raise UserError(
                self.env._("Somebody closed or cancelled this appointment meanwhile.")
            )

    @api.model
    def _sees_all_bookings(self):
        return self.env.su or self.env.user.has_group("pan_appointments.group_user")

    @api.model
    def _pan_gantt_rows(self, field_name, domain, start, stop):
        """Everybody and everything that can be booked, also without bookings, within what is searched for."""
        if field_name not in ROWS:
            return super()._pan_gantt_rows(field_name, domain, start, stop)
        self = self.with_context(active_test=True)
        based_on = "users" if field_name == "user_id" else "resources"
        everything = self._sees_all_bookings()
        kinds = Domain("based_on", "=", based_on)
        asked = self._get_asked(domain, "type_id")
        if based_on == "users":
            people = self.env.user
            if everything or not asked.is_true():
                kinds = self.env["pan.appointment.type"].search(kinds & asked)
                people = kinds.sudo().user_ids.sudo(False)
                people = people if everything else people & self.env.user
            found = self.env["res.users"].search(
                Domain("id", "in", people.ids)
                & Domain("share", "=", False)
                & self._get_asked(domain, "user_id"),
                order="name, id",
            )
        else:
            if not everything:
                # Theirs to answer for, as the bookings they see
                kinds &= Domain("user_id", "=", self.env.uid)
            limit = Domain.TRUE
            if not everything or not asked.is_true():
                types = self.env["pan.appointment.type"].search(kinds & asked)
                limit = Domain("id", "in", types.sudo().resource_ids.ids)
            found = self.env["pan.appointment.resource"].search(
                limit & self._get_asked(domain, "resource_ids")
            )
        return [{"id": record.id, "name": record.name} for record in found.sudo()]

    @api.model
    def _get_asked(self, domain, field_name):
        """What a search says about the type, the person or the resource, as a domain on their own model."""
        model = self.env[self._fields[field_name].comodel_name]

        def translate(condition):
            operator, value = condition.operator, condition.value
            if operator in ("any", "any!"):
                return Domain(value)
            texts = value if isinstance(value, (list, tuple, set)) else [value]
            by_name = "like" in operator or any(isinstance(v, str) for v in texts)
            return Domain(model._rec_name if by_name else "id", operator, value)

        domain = Domain(domain)
        both = getattr(domain, "OPERATOR", None) == "&"
        result = Domain.TRUE
        for part in domain.children if both else [domain]:
            names = {c.field_expr for c in part.iter_conditions()}
            if names == {field_name}:
                result &= part.map_conditions(translate)
        return result

    @api.model
    def _pan_gantt_row_info(self, field_name, values, start, stop):
        info = super()._pan_gantt_row_info(field_name, values, start, stop)
        if field_name not in ROWS or not values:
            return info
        self = self.with_context(active_test=True)
        values = values.with_env(self.env).exists()
        if field_name == "user_id":
            if not self._sees_all_bookings():
                values &= self.env.user
            rows = self._get_people_info(values, start, stop)
        else:
            rows = self._get_resources_info(values, start, stop)
        for id_, row in rows.items():
            info[id_] = {**info.get(id_, {}), **row}
        return info

    def _get_people_info(self, people, start, stop):
        Type = self.env["pan.appointment.type"]
        opened, endless = Type._get_people_open(people, start, stop)
        busy = defaultdict(list)
        probe = Type.sudo().new({"tz": self.env.user.tz or "UTC"})
        probe._add_calendar(busy, people.sudo(), start, stop)
        resources = {r: p.id for p in people.sudo() for r in p.resource_ids if r.active}
        leaves = self._get_leaves(resources, start, stop)
        result = {}
        for person in people:
            i = person.id
            row = self._get_row(
                opened[i], leaves.get(i, []), self.env._("Time Off"), start, stop
            )
            # Elsewhere in their calendar. Lighter, as a colleague may plan there
            row["unavailable"] += [
                (first, last, self.env._("Busy"), True)
                for first, last in merge(busy[i])
            ]
            if i in endless:
                row.pop("capacity")
            row["image"] = f"/web/image/res.users/{i}/avatar_128"
            result[i] = row
        return result

    def _get_resources_info(self, resources, start, stop):
        Type = self.env["pan.appointment.type"]
        opened, endless = Type._get_resources_open(resources, start, stop)
        beneath = {r.resource_id: r.id for r in resources.sudo()}
        leaves = self._get_leaves(beneath, start, stop)
        uses = defaultdict(list)
        for line in self.env["pan.appointment.booking.line"].search_fetch(
            [
                ("resource_id", "in", resources.ids),
                ("state", "in", HOLDING),
                ("start", "<", stop),
                ("stop", ">", start),
            ],
            ["resource_id", "start", "stop", "capacity_reserved"],
        ):
            uses[line.resource_id.id].append(
                (line.start, line.stop, line.capacity_reserved)
            )
        pictures = resources.sudo().filtered("image_128")
        result = {}
        for resource in resources.sudo():
            i = resource.id
            row = self._get_row(opened[i], leaves[i], self.env._("Closed"), start, stop)
            if i in endless:
                row.pop("capacity")
            if resource.capacity > 1:
                row["note"] = self.env._(
                    "%(used)s of %(capacity)s people",
                    used=peak(uses[i], start, stop),
                    capacity=resource.capacity,
                )
            if resource in pictures:
                row["image"] = f"/web/image/pan.appointment.resource/{i}/image_128"
            result[i] = row
        return result

    @api.model
    def _get_leaves(self, resources, start, stop):
        """Time off and closures, by the id ``resources`` gives to each of Odoo's resources. Only when, never why."""
        result = defaultdict(list)
        leaves = (
            self.env["resource.calendar.leaves"]
            .sudo()
            .search_fetch(
                [
                    ("resource_id", "in", [r.id for r in resources]),
                    ("time_type", "=", "leave"),
                    ("date_from", "<", stop),
                    ("date_to", ">", start),
                ],
                ["resource_id", "date_from", "date_to"],
            )
        )
        for leave in leaves:
            result[resources[leave.resource_id]].append(
                (leave.date_from, leave.date_to)
            )
        return {i: merge(result[i]) for i in resources.values()}

    @api.model
    def _get_row(self, opened, leaves, reason, start, stop):
        """What is closed, and the hours that are left.

        Of more days than one the view draws whole half days. Time off is kept as 8:00 to 17:00, so it goes on over the
        hours of that day nobody works.
        """
        closed = invert(opened, start, stop)
        away = leaves
        if stop - start > timedelta(days=1, hours=1):
            tz = self.env.user.tz or "UTC"
            away = []
            everything = merge([*closed, *leaves])
            for first, last in leaves:
                a, b = next(i for i in everything if i[0] <= first and last <= i[1])
                morning = day_start(to_local(first, tz).date(), tz)
                last_day = to_local(last - timedelta(seconds=1), tz).date()
                night = day_start(last_day + timedelta(days=1), tz)
                away.append((max(a, morning), min(b, night)))
        return {
            "unavailable": [
                *((first, last, False) for first, last in closed),
                *((first, last, reason) for first, last in away),
            ],
            "capacity": round(get_hours(opened), 2),
        }
