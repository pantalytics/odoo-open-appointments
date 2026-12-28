# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo import SUPERUSER_ID, api
from odoo.fields import Command


def migrate(cr, version):
    """The right User held the one to change contacts. It does not any more: who had it that way gets it by itself, so
    that the update takes nothing away. Who gets User from now on does not get it."""
    env = api.Environment(cr, SUPERUSER_ID, {"active_test": False})
    group = env.ref("pan_appointments.group_user")
    contacts = env.ref("base.group_partner_manager")
    if contacts not in group.implied_ids:
        return
    had = group.all_user_ids
    group.implied_ids = [Command.unlink(contacts.id)]
    env.flush_all()
    env.invalidate_all()
    lost = had.filtered(lambda user: contacts not in user.all_group_ids)
    contacts.user_ids = [Command.link(user.id) for user in lost]
