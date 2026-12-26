# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError, UserError
from odoo.fields import Command
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestRights(AppointmentCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner = cls._user("planner", "pan_appointments.group_user")
        cls.boss = cls._user("boss", "pan_appointments.group_manager")
        cls.mine = cls._book()
        cls.yours = cls._book(user_id=cls.bob.id)

    def test_employee_sees_own(self):
        Booking = self.env["pan.appointment.booking"].with_user(self.ann)
        self.assertEqual(Booking.search([]), self.mine)
        with self.assertRaises(AccessError):
            self.yours.with_user(self.ann).contact_name
        with self.assertRaises(AccessError):
            self.mine.with_user(self.ann).write({"note": "x"})
        with self.assertRaises(AccessError):
            self.mine.with_user(self.ann).token

    def test_employee_handles_own(self):
        self.mine.with_user(self.ann).action_cancel()
        wizard = self.env["pan.appointment.cancel"].with_user(self.ann)
        wizard.create({"booking_ids": [Command.set(self.mine.ids)]}).action_apply()
        self.assertEqual(self.mine.state, "cancelled")
        with self.assertRaises(AccessError):
            wizard.create({"booking_ids": [Command.set(self.yours.ids)]}).action_apply()
        self.assertEqual(self.yours.state, "booked")

    def test_responsible_without_a_person(self):
        room = self._resource()
        kind = self._type(
            based_on="resources", user_ids=[], resource_ids=[Command.set(room.ids)]
        )
        booking = self._online(kind, at(2, 9))
        self.assertIn(
            booking, self.env["pan.appointment.booking"].with_user(self.ann).search([])
        )
        self.assertNotIn(
            booking, self.env["pan.appointment.booking"].with_user(self.bob).search([])
        )

    def test_user_handles_all(self):
        self.yours.with_user(self.planner).write({"start": at(3, 8)})
        booking = (
            self.env["pan.appointment.booking"]
            .with_user(self.planner)
            .create(
                {
                    "type_id": self.kind.id,
                    "partner_id": self.customer.id,
                    "start": at(4, 8),
                }
            )
        )
        self.assertTrue(booking.event_id)
        self.assertIn("/appointments/booking/", booking.url)
        with self.assertRaises(AccessError):
            booking.unlink()
        booking._cancel()
        booking.with_user(self.boss).unlink()

    def test_user_makes_own_types_only(self):
        Type = self.env["pan.appointment.type"].with_user(self.planner)
        kind = Type.create({"name": "Mine", "category": "anytime"})
        kind.name = "Ours"
        with self.assertRaises(UserError):
            kind.is_published = True
        with self.assertRaises(AccessError):
            Type.create({"name": "All week"})
        with self.assertRaises(AccessError):
            self.kind.with_user(self.planner).name = "x"
        with self.assertRaises(AccessError):
            self.kind.slot_ids[0].with_user(self.planner).start_hour = 8

    def test_user_shares_any_type(self):
        self.assertTrue(self.kind.with_user(self.planner).action_share()["res_id"])

    def test_employee_does_not_share(self):
        with self.assertRaises(AccessError):
            self.env["pan.appointment.invite"].with_user(self.ann).search([])

    def test_manager_publishes(self):
        self.kind.with_user(self.boss).action_toggle_published()
        self.assertTrue(self.kind.is_published)

    @mute_logger("odoo.addons.base.models.ir_model")
    def test_nobody_else(self):
        portal = self._user("portal", "base.group_portal")
        public = self.env.ref("base.public_user")
        for user in (portal, public):
            for model in (
                "booking",
                "type",
                "resource",
                "invite",
                "answer.input",
                "booking.line",
            ):
                with self.assertRaises(AccessError):
                    self.env[f"pan.appointment.{model}"].with_user(user).search([])

    def test_other_company(self):
        company = self.env["res.company"].create({"name": "Other"})
        stranger = self._user(
            "stranger", "pan_appointments.group_manager",
            company_id=company.id, company_ids=[Command.set(company.ids)],
        )  # fmt: skip
        self.kind.company_id = self.env.company
        env = self.env(user=stranger, context={"allowed_company_ids": company.ids})
        self.assertFalse(env["pan.appointment.booking"].search([]))
        self.assertNotIn(self.kind, env["pan.appointment.type"].search([]))
        self.assertFalse(env["pan.appointment.booking.line"].search([]))

    def test_sentinel_is_not_a_word(self):
        """A context over RPC cannot switch the checks off."""
        for value in (True, 1, "RAW", {}):
            with self.assertRaises(UserError):
                self.mine.with_user(self.planner).with_context(pan_raw=value).write(
                    {"user_id": self.bob.id}
                )
