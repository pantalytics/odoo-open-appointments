# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class AppointmentShare(models.TransientModel):
    _inherit = "pan.appointment.share"

    opportunity_id = fields.Many2one(
        "crm.lead", readonly=True, groups="sales_team.group_sale_salesman"
    )
