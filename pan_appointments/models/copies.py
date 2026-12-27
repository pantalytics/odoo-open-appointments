# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import fields, models

from .booking import OPEN


class AppointmentType(models.Model):
    _inherit = "pan.appointment.type"

    cc_partner_ids = fields.Many2many(
        "res.partner",
        "pan_appointment_type_cc_rel",
        string="Copy To",
        help="Get an email about every booking, move and cancellation, also when they are not there.",
    )

    def _get_shown(self):
        """They are mailed as superuser: only who is chosen by somebody that can see them."""
        kind = self.sudo().with_context(active_test=False)
        return (*super()._get_shown(), kind.cc_partner_ids)


class AppointmentBooking(models.Model):
    """Who gets a copy hears what a colleague hears: without the link of the customer, each in a mail of their own."""

    _inherit = "pan.appointment.booking"

    def _tell(self, news, but=None):
        super()._tell(news, but)
        for booking in self.sudo():
            copies = booking._get_copies()
            booking._notify(copies - (but or copies.browse()), news)

    def _tell_new_people(self, before):
        """For another customer it is a new appointment, for who gets a copy as well."""
        told = super()._tell_new_people(before)
        key = self._get_customer_key(self.partner_id, self.email)
        if before["customer"] != key and self.state in OPEN:
            copies = self._get_copies()
            self._notify(copies - told, self.state)
            told |= copies
        return told

    def _get_copies(self):
        """Without who hears of it already."""
        self.ensure_one()
        me = self.env.user.partner_id
        told = self.partner_id | self.guest_ids | self._get_colleagues()
        told |= self.user_id.partner_id
        if not self.env.context.get("pan_online"):
            told |= me
        known = {self.email, *told.mapped("email_normalized")}
        copies = self.type_id.sudo().cc_partner_ids.filtered("active") - told
        return copies.filtered(
            lambda p: p.email_normalized and p.email_normalized not in known
        )
