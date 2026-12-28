# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import Form, tagged

from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestShare(AppointmentCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner = cls._user("planner", "pan_appointments.group_user")
        cls.Share = cls.env["pan.appointment.share"].with_user(cls.planner)

    def _times(self, *starts, **vals):
        times = [Command.create({"start": start}) for start in starts]
        return self.Share.create({"what": "times", "time_ids": times, **vals})

    def test_a_type(self):
        with Form(self.Share) as form:
            form.type_ids = self.kind
        share = form.record
        action = share.action_share()
        self.assertEqual(action["res_model"], "pan.appointment.invite")
        invite = self.env["pan.appointment.invite"].browse(action["res_id"])
        self.assertEqual(invite.type_ids, self.kind)
        # Pressed twice, and the same as sharing the type
        self.assertEqual(share.action_share()["res_id"], invite.id)
        self.assertEqual(self.kind.action_share()["res_id"], invite.id)

    def test_chosen_times(self):
        share = self._times(at(3, 13), at(2, 8), at(2, 8), duration=0.5)
        invite = self.env["pan.appointment.invite"].browse(
            share.action_share()["res_id"]
        )
        kind = invite.type_ids
        self.assertFalse(kind.is_published)
        self.assertEqual((kind.create_uid, kind.user_ids), (self.planner, self.planner))
        free = [f[:2] for f in kind._get_free(at(1, 9), at(9, 0))]
        self.assertEqual(free, [(at(2, 8), at(2, 8, 30)), (at(3, 13), at(3, 13, 30))])
        self.assertEqual(share.action_share()["res_id"], invite.id)

    def test_on_saturday_or_taken(self):
        """What somebody chose on purpose is offered, or they hear why not."""
        self._times(at(6, 8)).action_share()
        self._book(start=at(2, 8), user_id=self.ann.id)
        people = [Command.set(self.ann.ids)]
        with self.assertRaisesRegex(UserError, "Nobody is free at"):
            self._times(at(2, 8), at(3, 8), user_ids=people).action_share()

    def test_wrong(self):
        for share in (
            self._times(),
            self._times(at(1, 7)),
            self._times(at(2, 8), duration=0),
            self._times(at(2, 8), name=" "),
            self.Share.create({}),
        ):
            with self.assertRaises(UserError):
                share.action_share()
        with self.assertRaises(AccessError):
            self.Share.with_user(self.ann).create({})
