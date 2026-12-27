# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.common import at
from odoo.fields import Command
from odoo.tests import tagged

from .common import CrmCase


@tagged("post_install", "-at_install")
class TestSalesperson(CrmCase):
    """Bob has the fewest that week, so without the option it is always Bob."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kind.write(
            {
                "create_opportunity": False,
                "same_salesperson": True,
                "user_ids": [Command.set((cls.ann | cls.bob).ids)],
            }
        )
        busy = cls._type(user_ids=[Command.set(cls.ann.ids)])
        cls._book(busy, at(4, 8), partner_id=cls.other.id)

    def test_nobody_known(self):
        self.assertEqual(self._online().user_id, self.bob)

    def test_of_the_contact(self):
        self.customer.user_id = self.ann
        self.assertEqual(self._online().user_id, self.ann)
        # Not free: somebody else, and no refusal
        self.assertEqual(self._online().user_id, self.bob)
        self.kind.same_salesperson = False
        self.assertEqual(self._online(start=at(2, 9)).user_id, self.bob)

    def test_of_an_open_opportunity(self):
        self.customer.user_id = self.bob
        lead = self._lead()
        self.assertEqual(self._online().user_id, self.ann)
        lead.action_set_lost()
        self.assertEqual(self._online(start=at(2, 9)).user_id, self.bob)
        lead.action_unarchive()
        lead.action_set_won()
        self.assertEqual(self._online(start=at(2, 10)).user_id, self.bob)

    def test_of_the_company_of_the_customer(self):
        firm = self.env["res.partner"].create(
            {"name": "Firm", "is_company": True, "user_id": self.ann.id}
        )
        self.customer.parent_id = firm
        self.customer.user_id = False
        self.assertEqual(self._online().user_id, self.ann)

    def test_not_in_the_type_or_the_link(self):
        eve = self._user("eve")
        self.customer.user_id = eve
        self.assertEqual(self._online().user_id, self.bob)
        self.customer.user_id = self.ann
        booking = self._online(start=at(2, 9), who=self.bob)
        self.assertEqual(booking.user_id, self.bob)

    def test_customer_chooses(self):
        self.customer.user_id = self.ann
        self.kind.assign = "time_first"
        self.assertEqual(self._online(who=self.bob).user_id, self.bob)

    def test_other_company(self):
        company = self.env["res.company"].create({"name": "Other"})
        self.ann.company_ids = [Command.link(company.id)]
        self._lead(company_id=company.id)
        self.assertEqual(self._online().user_id, self.bob)

    def test_by_hand_and_moved(self):
        self.customer.user_id = self.ann
        booking = self._book()
        self.assertEqual(booking.user_id, self.ann)
        booking.with_context(pan_online=True)._move_online(at(2, 9), None)
        self.assertEqual(booking.user_id, self.ann)

    def test_times_say_nothing(self):
        before = self._starts()
        self.customer.user_id = self.ann
        self._lead()
        self.assertEqual(self._starts(), before)
