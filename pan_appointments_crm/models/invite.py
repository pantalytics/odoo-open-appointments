# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class AppointmentInvite(models.Model):
    _inherit = "pan.appointment.invite"

    opportunity_id = fields.Many2one(
        "crm.lead",
        "Opportunity",
        index="btree_not_null",
        ondelete="set null",
        copy=False,
        groups="sales_team.group_sale_salesman",
    )

    def _get_subjects(self):
        return [*super()._get_subjects(), "opportunity_id"]
