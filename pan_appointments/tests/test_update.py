# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from importlib.util import module_from_spec, spec_from_file_location

from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import file_path

from .common import AppointmentCase


@tagged("post_install", "-at_install")
class TestUpdate(AppointmentCase):
    def test_nobody_loses_the_right_on_contacts(self):
        """To 19.0.1.1.0, where the right User lets go of the one to change contacts."""
        path = "pan_appointments/migrations/19.0.1.1.0/post-migrate.py"
        spec = spec_from_file_location("post_migrate", file_path(path))
        script = module_from_spec(spec)
        spec.loader.exec_module(script)
        group = self.env.ref("pan_appointments.group_user")
        contacts = self.env.ref("base.group_partner_manager")
        ours, both = "pan_appointments.group_user", "base.group_partner_manager"
        through = self._user("through", ours)
        gone = self._user("gone", "pan_appointments.group_manager")
        gone.active = False
        by_hand = self._user("hand", f"{ours},{both}")
        only = self._user("only", f"base.group_user,{both}")
        group.implied_ids = [Command.link(contacts.id)]

        script.migrate(self.env.cr, "19.0.1.0.0")
        self.env.invalidate_all()
        self.assertNotIn(contacts, group.all_implied_ids)
        for user in (through, gone, by_hand, only):
            self.assertIn(contacts, user.group_ids, user.name)
        self.assertNotIn(contacts, self.ann.all_group_ids)
        self.assertNotIn(contacts, self._user("later", ours).all_group_ids)

        # Taken away afterwards by somebody: a second run does not give it back
        through.group_ids = [Command.unlink(contacts.id)]
        script.migrate(self.env.cr, "19.0.1.1.0")
        self.env.invalidate_all()
        self.assertNotIn(contacts, through.all_group_ids)
