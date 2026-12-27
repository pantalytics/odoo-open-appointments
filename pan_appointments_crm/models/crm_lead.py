# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models
from odoo.addons.pan_appointments.models.booking import RAW


class CrmLead(models.Model):
    _inherit = "crm.lead"

    pan_booking_ids = fields.One2many(
        "pan.appointment.booking", "opportunity_id", "Appointments"
    )
    pan_booking_count = fields.Integer(compute="_compute_pan_booking_count")

    def _compute_pan_booking_count(self):
        """The ones that who looks may see."""
        groups = self.env["pan.appointment.booking"]._read_group(
            [("opportunity_id", "in", self.ids)], ["opportunity_id"], ["__count"]
        )
        counts = {lead.id: count for lead, count in groups}
        for lead in self:
            lead.pan_booking_count = counts.get(lead.id, 0)

    def log_meeting(self, meeting):
        """An appointment writes its own message here, a request too."""
        if self.env.context.get("pan_from_booking") is RAW:
            return self.env["mail.message"]
        return super().log_meeting(meeting)

    def _merge_dependences(self, opportunities):
        """The appointments and the links go to the one that stays. As superuser: they can be with a colleague."""
        result = super()._merge_dependences(opportunities)
        for model in ("pan.appointment.booking", "pan.appointment.invite"):
            records = self.env[model].sudo().with_context(active_test=False)
            records = records.search([("opportunity_id", "in", opportunities.ids)])
            records.write({"opportunity_id": self.id})
            if model == "pan.appointment.booking":
                # Odoo takes those along that it finds, not the ones of what was cancelled
                events = records.event_id.with_context(pan_from_booking=RAW)
                events.write({"opportunity_id": self.id})
        return result

    def action_pan_share(self):
        self.ensure_one()
        return self.env["pan.appointment.share"]._get_action(opportunity_id=self.id)

    def action_pan_bookings(self):
        self.ensure_one()
        action = self.env["ir.actions.act_window"]._for_xml_id(
            "pan_appointments.booking_action"
        )
        return {
            **action,
            "domain": [("opportunity_id", "=", self.id)],
            "context": {"create": False},
        }
