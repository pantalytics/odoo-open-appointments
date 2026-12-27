# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models

INTERVIEWER = "hr_recruitment.group_hr_recruitment_interviewer"


class AppointmentInvite(models.Model):
    _inherit = "pan.appointment.invite"

    applicant_id = fields.Many2one(
        "hr.applicant",
        "Applicant",
        index="btree_not_null",
        ondelete="set null",
        copy=False,
        groups=INTERVIEWER,
    )

    def _get_subjects(self):
        return [*super()._get_subjects(), "applicant_id"]


class AppointmentBooking(models.Model):
    _inherit = "pan.appointment.booking"

    applicant_id = fields.Many2one(
        "hr.applicant",
        "Applicant",
        index="btree_not_null",
        ondelete="set null",
        copy=False,
        readonly=True,
        groups=INTERVIEWER,
    )
