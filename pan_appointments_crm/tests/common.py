# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import MailCase

SALES = "sales_team.group_sale_salesman"
ALL_SALES = "sales_team.group_sale_salesman_all_leads"
USER = "pan_appointments.group_user"


class CrmCase(MailCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kind.create_opportunity = True
        cls.team = cls.env["crm.team"].create(
            {"name": "Ann's", "company_id": False, "member_ids": cls.ann.ids}
        )

    @classmethod
    def _lead(cls, **vals):
        return cls.env["crm.lead"].create(
            {
                "name": "Kitchen",
                "type": "opportunity",
                "partner_id": cls.customer.id,
                "user_id": cls.ann.id,
                **vals,
            }
        )

    def _notes(self, lead):
        """What was said on it after ``lead_mark``, the oldest first."""
        messages = lead.message_ids.filtered(lambda m: m.body).sorted("id")
        return [str(m.body) for m in messages if "data-oe-model" in m.body]
