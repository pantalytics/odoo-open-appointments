# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.exceptions import AccessError
from odoo.fields import Command
from odoo.tests import tagged

from .common import MailCase, at


@tagged("post_install", "-at_install")
class TestCopies(MailCase):
    """Contacts who hear of every appointment of a type, there or not."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.outside, cls.second = cls.env["res.partner"].create(
            [
                {"name": "Desk", "email": "desk@example.com", "lang": "en_US"},
                {"name": "Second", "email": "second@example.com"},
            ]
        )
        cls.kind.cc_partner_ids = cls.outside | cls.second

    def _one(self, partner):
        mail = self._mails(partner)
        self.assertEqual(len(mail), 1, mail.mapped("subject"))
        return mail

    def test_each_event_one_mail(self):
        booking = self._online()
        mail = self._one(self.outside)
        self.assertEqual(mail.subject, "New appointment: Carla, Advice")
        self.assertEqual(mail.recipient_ids, self.outside)
        self.assertNotIn(booking.token, mail.body_html)
        self.assertNotIn("/appointments/booking/", mail.body_html)
        self.assertNotIn("second@example.com", mail.body_html)
        self.assertIn("carla@example.com", mail.body_html)
        self._mark()
        booking._move_online(at(2, 9), self.ann)
        self.assertEqual(self._one(self.outside).subject, "Moved: Carla, Advice")
        self._mark()
        booking._cancel("Ill")
        self.assertEqual(self._one(self.second).subject, "Cancelled: Carla, Advice")
        self._mark()
        booking.note = "x"
        booking._cancel()
        self.assertFalse(self._mails())

    def test_no_other_customer(self):
        self.kind.user_capacity = 2
        self._online(partner_id=self.other.id, contact_name="Olaf", email="o@x.nl")
        self._mark()
        self._online()
        body = self._one(self.outside).body_html
        self.assertNotIn("Olaf", body)
        self.assertNotIn("o@x.nl", body)

    def test_who_hears_already(self):
        """The customer, the person, a follower, and a second contact with the address of the customer."""
        twin = self.env["res.partner"].create(
            {"name": "Twin", "email": "CARLA@example.com"}
        )
        self.kind.message_subscribe(self.bob.partner_id.ids)
        self.bob.group_ids = [
            Command.link(self.env.ref("pan_appointments.group_user").id)
        ]
        self.kind.cc_partner_ids = (
            self.customer | twin | self.ann.partner_id | self.bob.partner_id
        )
        self._online()
        self.assertFalse(self._mails(twin))
        for partner in (self.customer, self.ann.partner_id, self.bob.partner_id):
            self._one(partner)

    def test_not_who_does_it(self):
        planner = self._user("planner", "pan_appointments.group_user")
        self.kind.cc_partner_ids = planner.partner_id | self.outside
        booking = self._book()
        self._one(planner.partner_id)
        self._mark()
        booking.with_user(planner)._cancel()
        self.assertFalse(self._mails(planner.partner_id))
        self._one(self.outside)

    def test_another_customer(self):
        booking = self._online().with_context(pan_online=False)
        self._mark()
        booking.write({"partner_id": self.other.id, "start": at(2, 9)})
        self.assertEqual(
            self._one(self.outside).subject, "New appointment: Olaf Other, Advice"
        )

    def test_archived_over_and_imported(self):
        self.second.active = False
        self.outside.email = False
        self._online()
        self.assertFalse(self._mails(self.second) | self._mails(self.outside))
        self.outside.email = "desk@example.com"
        self._mark()
        self._book(start=at(1, 5, month=2))
        self.env["pan.appointment.booking"].with_context(
            pan_appointment_import=True
        ).create(
            {
                "type_id": self.kind.id,
                "partner_id": self.customer.id,
                "start": at(4, 8),
                "user_id": self.ann.id,
            }
        )
        self.assertFalse(self._mails(self.outside))

    def test_only_who_they_can_see(self):
        company = self.env["res.company"].create({"name": "Other"})
        hidden = self.env["res.partner"].create(
            {"name": "Hidden", "email": "h@example.com", "company_id": company.id}
        )
        planner = self._user("planner", "pan_appointments.group_user")
        Type = self.env["pan.appointment.type"].with_user(planner)
        kind = Type.create({"name": "Mine", "category": "anytime"})
        kind.cc_partner_ids = self.outside
        with self.assertRaises(AccessError):
            kind.cc_partner_ids = hidden
