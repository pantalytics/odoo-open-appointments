# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class AppointmentCancel(models.TransientModel):
    _name = "pan.appointment.cancel"
    _description = "Cancel Appointment"

    booking_ids = fields.Many2many("pan.appointment.booking", required=True)
    reason = fields.Text(help="The customer reads this.")

    def action_apply(self):
        self.booking_ids._check_handle()._cancel(self.reason)
        return {"type": "ir.actions.act_window_close"}
