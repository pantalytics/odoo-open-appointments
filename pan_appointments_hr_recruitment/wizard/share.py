# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models

from ..models.appointments import INTERVIEWER


class AppointmentShare(models.TransientModel):
    _inherit = "pan.appointment.share"

    applicant_id = fields.Many2one("hr.applicant", readonly=True, groups=INTERVIEWER)
