# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models


class AppointmentType(models.Model):
    _inherit = "pan.appointment.type"

    create_opportunity = fields.Boolean("Create Opportunities")
    team_id = fields.Many2one(
        "crm.team",
        "Sales Team",
        ondelete="set null",
        domain="[('company_id', 'in', [False, company_id])]",
        help="Empty: the team of the salesperson.",
    )
    same_salesperson = fields.Boolean(
        "Own Salesperson First",
        help="A customer who has a salesperson gets that one, when they are free.",
    )

    def _get_salespeople(self, partner, invite):
        """Who sells to this customer already, the most likely first."""
        self.ensure_one()
        people = self.env["res.users"].sudo()
        if (
            not self.same_salesperson
            or self.based_on != "users"
            or self.assign != "auto"
        ):
            return people
        partner = partner.sudo()
        company = partner.commercial_partner_id
        people = invite.sudo().opportunity_id.user_id
        people |= self._get_salespeople_of("=", partner) | partner.user_id
        return people | self._get_salespeople_of("child_of", company) | company.user_id

    def _get_salespeople_of(self, operator, partner):
        domain = [
            ("partner_id", operator, partner.id),
            ("type", "=", "opportunity"),
            ("won_status", "=", "pending"),
            ("user_id", "!=", False),
            ("company_id", "in", [False, self._get_company().id]),
        ]
        Lead = self.env["crm.lead"].sudo()
        return Lead.search(domain, order="create_date desc, id desc", limit=20).user_id

    def _pick_person(self, ids, start):
        for user_id in self.env.context.get("pan_salespeople") or []:
            if user_id in ids:
                return self.env["res.users"].sudo().browse(user_id)
        return super()._pick_person(ids, start)
