# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import models


class Applicant(models.Model):
    _inherit = "hr.applicant"

    def action_pan_share(self):
        self.ensure_one()
        return self.env["pan.appointment.share"]._get_action(applicant_id=self.id)
