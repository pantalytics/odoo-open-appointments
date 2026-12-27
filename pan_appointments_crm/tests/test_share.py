# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import at
from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import tagged

from .common import SALES, USER, CrmCase


@tagged("post_install", "-at_install")
class TestShareOpportunity(CrmCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.seller = cls._user("seller", f"{USER},{SALES}")
        cls.lead = cls._lead(user_id=cls.seller.id)

    def _share(self, lead=None, user=None, **vals):
        """As the button on the opportunity does."""
        action = (lead or self.lead).with_user(user or self.seller).action_pan_share()
        Share = self.env["pan.appointment.share"].with_user(user or self.seller)
        share = Share.with_context(**action["context"]).create(vals)
        return self.env["pan.appointment.invite"].browse(share.action_share()["res_id"])

    def test_booking_belongs_to_it(self):
        invite = self._share(type_ids=self.kind.ids)
        self.assertEqual(invite.opportunity_id, self.lead)
        before = self.env["crm.lead"].search_count([])
        booking = self._online(invite_id=invite.id)
        self.assertEqual(booking.opportunity_id, self.lead)
        self.assertEqual(booking.event_id.opportunity_id, self.lead)
        self.assertEqual(self.env["crm.lead"].search_count([]), before)
        self.assertEqual(len(self._notes(self.lead)), 1)
        self.assertEqual(self.lead.with_user(self.seller).pan_booking_count, 1)

    def test_request_is_told(self):
        self.kind.auto_confirm = False
        booking = self._online(invite_id=self._share(type_ids=self.kind.ids).id)
        self.assertEqual(booking.opportunity_id, self.lead)
        self.assertIn("To Confirm", self._notes(self.lead)[-1])

    def test_the_link_is_not_the_one_of_everybody(self):
        invite = self._share(type_ids=self.kind.ids)
        self.assertEqual(self._share(type_ids=self.kind.ids), invite)
        public = self.kind.action_share()["res_id"]
        self.assertNotEqual(public, invite.id)
        planner = self._user("planner", USER)
        self.assertEqual(self.kind.with_user(planner).action_share()["res_id"], public)
        other = self._share(self._lead(user_id=self.seller.id), type_ids=self.kind.ids)
        self.assertNotIn(other.id, (invite.id, public))
        self.assertFalse(invite.copy().opportunity_id)

    def test_chosen_times(self):
        times = [
            Command.create({"start": at(2, 8)}),
            Command.create({"start": at(3, 8)}),
        ]
        invite = self._share(what="times", name="Kitchen", time_ids=times)
        booking = self._online(invite.type_ids, invite_id=invite.id)
        self.assertEqual(booking.opportunity_id, self.lead)
        self.assertEqual(booking.user_id, self.seller)

    def test_only_what_they_see(self):
        theirs = self._lead(user_id=self.ann.id)
        with self.assertRaises(AccessError):
            self._share(theirs.sudo(), type_ids=self.kind.ids)
        invite = self.kind.with_user(self.seller).action_share()["res_id"]
        invite = (
            self.env["pan.appointment.invite"].with_user(self.seller).browse(invite)
        )
        with self.assertRaises(AccessError):
            invite.opportunity_id = theirs
        with self.assertRaises(AccessError):
            invite.with_context(default_opportunity_id=theirs.id).create(
                {"type_ids": self.kind.ids}
            )
        with self.assertRaises(AccessError):
            invite.with_user(self._user("planner", USER)).write(
                {"opportunity_id": self.lead.id}
            )

    def test_invite_by_hand(self):
        """A link typed over RPC on a booking by hand does not write on an opportunity."""
        invite = self._share(type_ids=self.kind.ids)
        planner = self._user("planner", USER)
        booking = self._book().with_user(planner)
        booking.invite_id = invite
        new = (
            self.env["pan.appointment.booking"]
            .with_user(planner)
            .create(
                {
                    "type_id": self.kind.id,
                    "partner_id": self.other.id,
                    "start": at(3, 8),
                    "invite_id": invite.id,
                }
            )
        )
        self.assertNotEqual(new.sudo().opportunity_id, self.lead)

    def test_deleted_and_merged(self):
        invite = self._share(type_ids=self.kind.ids)
        other = self._lead(name="Big", priority="3")
        (other | self.lead).merge_opportunity()
        kept = (other | self.lead).exists()
        self.assertEqual(invite.opportunity_id, kept)
        kept.unlink()
        self.assertTrue(invite.exists())
        booking = self._online(invite_id=invite.id)
        self.assertTrue(booking.opportunity_id, "It is one like any other now")

    def test_salesperson_of_it(self):
        self.kind.write(
            {
                "same_salesperson": True,
                "user_ids": [Command.set((self.ann | self.seller).ids)],
            }
        )
        self.customer.user_id = self.ann
        invite = self._share(type_ids=self.kind.ids)
        booking = self._online(partner_id=self.other.id, invite_id=invite.id)
        self.assertEqual(booking.user_id, self.seller)
