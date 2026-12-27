# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from odoo import fields, models
from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tools import format_datetime


class AppointmentShare(models.TransientModel):
    """A link for one customer: to types that are there, or to a few times chosen for them."""

    _name = "pan.appointment.share"
    _description = "Share Appointment Times"

    what = fields.Selection(
        [("type", "Appointment Type"), ("times", "Chosen Times")],
        "Share",
        default="type",
        required=True,
    )
    type_ids = fields.Many2many("pan.appointment.type", string="Types")
    name = fields.Char("Title", default=lambda self: self.env._("Meeting"))
    user_ids = fields.Many2many(
        "res.users",
        string="People",
        domain="[('share', '=', False)]",
        default=lambda self: self.env.user,
    )
    duration = fields.Float(default=1.0)
    time_ids = fields.One2many("pan.appointment.share.time", "share_id", "Times")
    invite_id = fields.Many2one("pan.appointment.invite", "Link", readonly=True)

    def _get_action(self, **about):
        """The button on what the link is about."""
        return {
            "type": "ir.actions.act_window",
            "name": self.env._("Share Times"),
            "res_model": self._name,
            "view_mode": "form",
            "views": [(False, "form")],
            "target": "new",
            "context": {f"default_{name}": value for name, value in about.items()},
        }

    def action_share(self):
        self.ensure_one()
        if not self.invite_id:
            Invite = self.env["pan.appointment.invite"]
            types = self.type_ids if self.what == "type" else self._make_type()
            if not types:
                raise UserError(self.env._("Choose at least one type."))
            about = {}
            # As superuser: not everybody may read what a link can be about, but it has to be there for them
            for name in Invite._get_subjects():
                if record := self.sudo()[name]:
                    record.sudo(False).check_access("read")
                    about[name] = record.id
            self.invite_id = Invite._get_or_create(types, **about)
        return self.invite_id._get_share_action()

    def _make_type(self):
        """As who shares: a type of their own. Everybody books one of the times."""
        length = timedelta(minutes=round(self.duration * 60))
        starts = sorted(set(self.time_ids.mapped("start")))
        if not starts:
            raise UserError(self.env._("Choose at least one time."))
        if starts[0] <= fields.Datetime.now():
            raise UserError(self.env._("Choose times that are still to come."))
        if not (self.name or "").strip() or not self.user_ids or not length:
            raise UserError(self.env._("Fill in the title, the people and how long."))
        kind = self.env["pan.appointment.type"].create(
            {
                "name": self.name,
                "category": "custom",
                "based_on": "users",
                "assign": "auto",
                "duration": self.duration,
                "min_schedule_hours": 0,
                # Somebody chose these on purpose, also on a Saturday
                "respect_working_hours": False,
                "customer_limit": 1,
                "user_id": self.env.user.id,
                "user_ids": [Command.set(self.user_ids.ids)],
                "slot_ids": [
                    Command.create(
                        {
                            "slot_type": "unique",
                            "start_datetime": start,
                            "end_datetime": start + length,
                        }
                    )
                    for start in starts
                ],
            }
        )
        # As superuser, like the page itself: only whether somebody is free
        free = kind.sudo()._get_free(starts[0], starts[-1] + length)
        if taken := [s for s in starts if s not in {moment[0] for moment in free}]:
            times = "\n".join(format_datetime(self.env, start) for start in taken)
            raise UserError(self.env._("Nobody is free at:\n%s", times))
        return kind


class AppointmentShareTime(models.TransientModel):
    _name = "pan.appointment.share.time"
    _description = "Chosen Time"
    _order = "start, id"

    share_id = fields.Many2one(
        "pan.appointment.share", required=True, ondelete="cascade"
    )
    start = fields.Datetime(required=True)
