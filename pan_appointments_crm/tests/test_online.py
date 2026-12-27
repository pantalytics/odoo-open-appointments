# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests.online import OnlineCase
from odoo.fields import Command
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestOnline(OnlineCase):
    """Over HTTP, as a visitor."""

    def _leads(self, email="carla@example.com"):
        return self.env["crm.lead"].search([("email_normalized", "=", email)])

    def test_a_visitor(self):
        self.kind.create_opportunity = True
        self._book(phone="0123456")
        booking = self._bookings()
        lead = booking.opportunity_id
        self.assertEqual(lead, self._leads())
        self.assertEqual((lead.user_id, lead.phone), (self.ann, "0123456"))
        self.assertNotIn(
            self.env.ref("base.public_user").partner_id, lead.message_partner_ids
        )
        # Pressed twice, and afterwards moved and cancelled by the link in the mail
        data = {"start": self.text, "name": "Carla", "email": "carla@example.com"}
        self._post(f"/appointments/{self.kind.id}/book", key=booking.key, **data)
        self.assertEqual(len(self._leads()), 1)
        self._post(f"/appointments/booking/{booking.token}/cancel", reason="Ill")
        self.assertEqual(booking.state, "cancelled")
        self.assertIn("Ill", lead.message_ids[0].body)
        self.assertEqual(lead.message_ids[0].author_id, booking.partner_id)
        self.assertEqual(
            self.env["res.partner"].search_count(
                [("email_normalized", "=", "carla@example.com")]
            ),
            1,
        )

    def test_known_customer_stays_as_it_is(self):
        self.kind.create_opportunity = True
        carla = self.env["res.partner"].create(
            {"name": "Mrs Known", "email": "carla@example.com", "phone": "999"}
        )
        page = self._book(name="Imposter", phone="0123456")
        self.assertNotIn("Mrs Known", page.text)
        lead = self._leads()
        self.assertEqual((lead.partner_id, lead.phone), (carla, "999"))
        self.assertEqual((carla.name, carla.phone), ("Mrs Known", "999"))
        self.assertIn("0123456", lead.description)

    def test_link_of_an_opportunity(self):
        self.kind.write({"is_published": False, "create_opportunity": True})
        lead = self.env["crm.lead"].create(
            {"name": "Secret deal", "type": "opportunity"}
        )
        invite = self.env["pan.appointment.invite"].create(
            {"type_ids": self.kind.ids, "opportunity_id": lead.id}
        )
        page = self.url_open(f"/book/{invite.short_code}")
        self.assertNotIn("Secret deal", page.text)
        data = {"start": self.text, "invite": invite.token, "key": "k", "name": "Carla",
                "email": "carla@example.com", "opportunity_id": "1"}  # fmt: skip
        page = self._post(f"/appointments/{self.kind.id}/book", **data)
        self.assertNotIn("Secret deal", page.text)
        self.assertEqual(self._bookings().opportunity_id, lead)
        self.assertFalse(self._leads())

    def test_salesperson_is_not_told(self):
        """The page before booking is the same for who has a salesperson."""
        self.kind.write(
            {
                "same_salesperson": True,
                "user_ids": [Command.set((self.ann | self.bob).ids)],
            }
        )
        self.env["res.partner"].create(
            {"name": "Carla", "email": "carla@example.com", "user_id": self.bob.id}
        )
        page = self.url_open(f"/appointments/{self.kind.id}/details?start={self.text}")
        self.assertNotIn("bob-online", page.text)
        self.assertNotIn("ann-online", page.text)
        self._book()
        self.assertEqual(self._bookings().user_id, self.bob)
