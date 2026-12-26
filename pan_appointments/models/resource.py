# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models


class AppointmentResource(models.Model):
    """A room, a table, a machine: what can be booked and is not a person."""

    _name = "pan.appointment.resource"
    _description = "Appointment Resource"
    _inherit = ["resource.mixin", "image.mixin"]
    _order = "sequence, id"

    name = fields.Char(
        related="resource_id.name", store=True, readonly=False, required=True
    )
    active = fields.Boolean(
        related="resource_id.active", default=True, store=True, readonly=False
    )
    sequence = fields.Integer(default=10)
    description = fields.Html(translate=True)
    capacity = fields.Integer(default=1, required=True)
    shareable = fields.Boolean(
        help="Several bookings at the same time, up to the capacity."
    )
    # Open around the clock unless somebody sets working hours: a table is there on Saturday too.
    resource_calendar_id = fields.Many2one(
        default=False, help="Empty: always available."
    )
    linked_resource_ids = fields.Many2many(
        "pan.appointment.resource",
        "pan_appointment_resource_link",
        "resource_id",
        "linked_id",
        "Combine With",
        domain="[('id', '!=', id)]",
        help="Booked together when one alone is too small.",
    )
    linked_from_ids = fields.Many2many(
        "pan.appointment.resource",
        "pan_appointment_resource_link",
        "linked_id",
        "resource_id",
        "Combined From",
    )
    type_ids = fields.Many2many(
        "pan.appointment.type", "pan_appointment_type_resource_rel", string="Types"
    )
    line_ids = fields.One2many("pan.appointment.booking.line", "resource_id")

    _capacity_positive = models.Constraint(
        "CHECK(capacity > 0)", "The capacity has to be 1 or more."
    )

    @api.model
    def default_get(self, fields_list):
        # resource.mixin gives the working hours of the company
        values = super().default_get(fields_list)
        values["resource_calendar_id"] = self.env.context.get(
            "default_resource_calendar_id", False
        )
        return values

    @api.model_create_multi
    def create(self, vals_list):
        without = [
            not v.get("resource_calendar_id") and not v.get("resource_id")
            for v in vals_list
        ]
        for vals in vals_list:
            if not vals.get("resource_id"):
                vals["resource_calendar_id"] = vals.get("resource_calendar_id", False)
        # In Community nobody but an HR officer may make the resource of Odoo that is beneath it
        self.browse().check_access("create")
        self._check_beneath(vals_list)
        resources = super(AppointmentResource, self.sudo()).create(vals_list)
        for resource, always in zip(resources, without):
            if resource.resource_id.resource_type != "material":
                resource.resource_id.resource_type = "material"
            if always and resource.resource_id.calendar_id:
                resource.resource_id.calendar_id = False
        resources = resources.sudo(self.env.su)
        # Not in a company that is not theirs
        resources.check_access("create")
        return resources

    def _check_beneath(self, vals_list):
        """The one of a colleague is not renamed by making a room of it."""
        ids = [vals["resource_id"] for vals in vals_list if vals.get("resource_id")]
        if ids and not self.env.su:
            self.env["resource.resource"].browse(ids).check_access("write")

    def write(self, vals):
        """The name and the hours are those of Odoo's resource, which few may write."""
        self._check_beneath([vals])
        beneath = {
            "name", "active", "company_id", "resource_calendar_id", "tz",
        } & vals.keys()  # fmt: skip
        if not beneath or self.env.su:
            return super().write(vals)
        self.check_access("write")
        super(AppointmentResource, self.sudo()).write({f: vals[f] for f in beneath})
        self.invalidate_recordset()
        # Not into a company that is not theirs
        self.check_access("write")
        return super().write({f: v for f, v in vals.items() if f not in beneath})

    def copy_data(self, default=None):
        vals_list = super().copy_data(default)
        for resource, vals in zip(self, vals_list):
            vals["name"] = self.env._("%s (copy)", resource.name)
        return vals_list

    def _get_linked(self):
        """Everything this can be combined with, in both directions and further along the links."""
        found = todo = self
        while todo:
            todo = (todo.linked_resource_ids | todo.linked_from_ids) - found
            found |= todo
        return found
