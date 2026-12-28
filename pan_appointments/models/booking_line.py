# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class AppointmentBookingLine(models.Model):
    """The part of a resource one booking takes."""

    _name = "pan.appointment.booking.line"
    _description = "Appointment Resource Use"
    _order = "booking_id, id"
    _rec_name = "resource_id"

    booking_id = fields.Many2one(
        "pan.appointment.booking", required=True, index=True, ondelete="cascade"
    )
    resource_id = fields.Many2one(
        "pan.appointment.resource", required=True, index=True, ondelete="restrict"
    )
    capacity_reserved = fields.Integer("People")
    capacity_used = fields.Integer(
        "Places Taken", help="All of them when the resource is not shared."
    )
    type_id = fields.Many2one(related="booking_id.type_id", store=True, index=True)
    start = fields.Datetime(related="booking_id.start", store=True)
    stop = fields.Datetime(related="booking_id.stop", store=True)
    state = fields.Selection(related="booking_id.state", store=True)

    _booking_resource_unique = models.Constraint(
        "UNIQUE(booking_id, resource_id)", "This resource is in the booking already."
    )
