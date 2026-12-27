# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import api, models


class AppointmentInvite(models.Model):
    _inherit = "pan.appointment.invite"

    @api.depends("type_ids.website_id.domain")
    def _compute_url(self):
        super()._compute_url()

    @api.depends("type_ids.website_id.domain")
    def _compute_embed_html(self):
        super()._compute_embed_html()

    def get_base_url(self):
        """A link to types of one website has the address of that website."""
        kinds = self.sudo().type_ids if len(self) == 1 else []
        if kinds and len(kinds.website_id) == 1 and all(k.website_id for k in kinds):
            return kinds.website_id.get_base_url()
        return super().get_base_url()


class AppointmentBooking(models.Model):
    _inherit = "pan.appointment.booking"

    def get_base_url(self):
        """The customer comes back where they booked."""
        website = self.sudo().type_id.website_id if len(self) == 1 else None
        return website.get_base_url() if website else super().get_base_url()
