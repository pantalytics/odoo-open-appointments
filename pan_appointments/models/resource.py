# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, fields, models
from odoo.addons.resource.models.resource_mixin import ResourceMixin
from odoo.tools.misc import clean_context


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
        self.browse().check_access("create")
        self._check_beneath(vals_list)
        self.env["res.company"].browse(
            {vals["company_id"] for vals in vals_list if vals.get("company_id")}
        ).check_access("read")
        # In Community nobody but an HR officer may make the resource of Odoo that is beneath it. Only that one is
        # made as superuser, with nothing in it but these: what else is sent is written as who sent it
        Resource = (
            self.env["resource.resource"]
            .sudo()
            .with_context(clean_context(self.env.context))
        )
        for vals in vals_list:
            if vals.get("resource_id"):
                continue
            vals["resource_calendar_id"] = vals.get("resource_calendar_id", False)
            vals.setdefault("company_id", self.env.company.id)
            vals.setdefault("active", True)
            beneath = {
                "name": vals.get("name"),
                "active": vals["active"],
                "company_id": vals["company_id"],
                "calendar_id": vals["resource_calendar_id"],
                "resource_type": "material",
            }
            if tz := vals.pop("tz", False):
                beneath["tz"] = tz
            vals["resource_id"] = Resource.create(beneath).id
        return super().create(vals_list)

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
        # Not that of the mixin, which copies Odoo's resource as the user: ``create`` makes one
        vals_list = super(ResourceMixin, self).copy_data(default)
        for resource, vals in zip(self, vals_list):
            vals.pop("resource_id", None)
            for field in ("company_id", "resource_calendar_id"):
                vals.setdefault(field, resource[field].id)
            vals.setdefault("tz", resource.tz)
            if not (default or {}).get("name"):
                vals["name"] = self.env._("%s (copy)", resource.name)
        return vals_list

    def _get_linked(self):
        """Everything this can be combined with, in both directions and further along the links."""
        found = todo = self
        while todo:
            todo = (todo.linked_resource_ids | todo.linked_from_ids) - found
            found |= todo
        return found
