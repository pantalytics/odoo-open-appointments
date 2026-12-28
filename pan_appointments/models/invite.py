# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
import secrets

from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import consteq


class AppointmentInvite(models.Model):
    """A link to one or more types, with everybody or with some."""

    _name = "pan.appointment.invite"
    _description = "Appointment Link"
    _order = "id desc"
    _rec_name = "short_code"

    active = fields.Boolean(default=True)
    short_code = fields.Char(
        "Code",
        required=True,
        copy=False,
        default=lambda self: secrets.token_urlsafe(6).replace("_", "a"),
    )
    token = fields.Char(
        copy=False,
        required=True,
        readonly=True,
        default=lambda self: secrets.token_urlsafe(24),
        groups="pan_appointments.group_user",
    )
    type_ids = fields.Many2many(
        "pan.appointment.type",
        "pan_appointment_invite_type_rel",
        string="Types",
        required=True,
    )
    choice = fields.Selection(
        [("all", "Everybody and Everything"), ("some", "Only These")],
        "With",
        default="all",
        required=True,
    )
    user_ids = fields.Many2many("res.users", string="People")
    resource_ids = fields.Many2many("pan.appointment.resource", string="Resources")
    booking_ids = fields.One2many("pan.appointment.booking", "invite_id")
    booking_count = fields.Integer("Bookings", compute="_compute_booking_count")
    url = fields.Char("Link", compute="_compute_url")

    _short_code_unique = models.Constraint(
        "UNIQUE(short_code)", "This code is in use for another link."
    )

    @api.model_create_multi
    def create(self, vals_list):
        invites = super().create(vals_list)
        invites._check_types()
        return invites

    def write(self, vals):
        result = super().write(vals)
        self._check_types()
        return result

    def _check_types(self):
        """Who has the link books: only for types that who makes it can see."""
        if not self.env.su:
            self.sudo().type_ids.sudo(False).check_access("read")

    @api.constrains("short_code")
    def _check_short_code(self):
        for invite in self:
            if not re.fullmatch(r"[A-Za-z0-9_-]{3,60}", invite.short_code or ""):
                raise ValidationError(
                    self.env._(
                        "A code has 3 or more letters, digits, dashes or underscores."
                    )
                )

    @api.constrains("type_ids", "choice", "user_ids", "resource_ids")
    def _check_choice(self):
        for invite in self:
            if not invite.type_ids:
                raise ValidationError(self.env._("Choose at least one type."))
            for kind in invite.type_ids if invite.choice == "some" else []:
                if not invite._get_who(kind):
                    raise ValidationError(
                        self.env._(
                            '"%s" has none of the people or resources chosen here.',
                            kind.name,
                        )
                    )

    @api.depends("booking_ids")
    def _compute_booking_count(self):
        counts = dict(
            self.env["pan.appointment.booking"]._read_group(
                [("invite_id", "in", self.ids)], ["invite_id"], ["__count"]
            )
        )
        for invite in self:
            invite.booking_count = counts.get(invite, 0)

    @api.depends("short_code")
    def _compute_url(self):
        for invite in self:
            invite.url = f"{invite.get_base_url()}/book/{invite.short_code or ''}"

    def _get_or_create(self, types, **about):
        """The link to these types for everybody, or the one that is about ``about`` only."""
        domain = [("choice", "=", "all"), ("type_ids", "in", types.ids)]
        # As superuser: not everybody may read what a link can be about
        domain += [(name, "=", about.get(name, False)) for name in self._get_subjects()]
        found = self.sudo().search(domain).sudo(False)._filtered_access("read")
        found = found.filtered(lambda i: i.type_ids == types)
        return found[:1] or self.create({"type_ids": [(6, 0, types.ids)], **about})

    def _get_share_action(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Share"),
            "res_model": "pan.appointment.invite",
            "res_id": self.id,
            "view_mode": "form",
            "views": [(self.env.ref("pan_appointments.invite_form_share").id, "form")],
            "target": "new",
        }

    def _get_share_action(self):
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Share"),
            "res_model": "pan.appointment.invite",
            "res_id": self.id,
            "view_mode": "form",
            "views": [(self.env.ref("pan_appointments.invite_form_share").id, "form")],
            "target": "new",
        }

    def _get_by_token(self, token):
        invite = self.sudo().search([("token", "=", token)], limit=1) if token else self
        return invite if invite and consteq(invite.token, token) else self.browse()

    def _get_who(self, kind):
        """The people or resources of ``kind`` this link is for."""
        everybody = (
            kind._get_people() if kind.based_on == "users" else kind._get_resources()
        )
        if self.choice != "some":
            return everybody
        mine = self.sudo()
        some = mine.user_ids if kind.based_on == "users" else mine.resource_ids
        return everybody & some
