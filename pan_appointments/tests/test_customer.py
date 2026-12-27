# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from unittest.mock import patch

from odoo.exceptions import AccessError
from odoo.tests import Form, tagged

from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestCustomer(AppointmentCase):
    """A new customer, made by who may handle appointments and not change contacts."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.planner = cls._user("planner", "pan_appointments.group_user")
        cls.boss = cls._user("boss", "pan_appointments.group_manager")

    def test_user_makes_a_customer(self):
        """By the booking, without the right to change contacts."""
        with self.assertRaises(AccessError):
            self.env["res.partner"].with_user(self.planner).create({"name": "N"})
        with self.assertRaises(AccessError):
            self.customer.with_user(self.boss).name = "x"
        with Form(self.env["pan.appointment.booking"].with_user(self.planner)) as form:
            form.type_id = self.kind
            form.start = at(4, 8)
            form.user_id = self.ann
            form.contact_name = "Nina New"
            form.email = "Nina@example.com"
            form.phone = "+32 2 290 34 90"
        booking = form.record
        partner = booking.partner_id
        self.assertEqual(
            (partner.name, partner.email_normalized, partner.phone),
            ("Nina New", "nina@example.com", "+32 2 290 34 90"),
        )
        self.assertEqual(booking.state, "booked")
        self.assertEqual(len(booking.partner_id), 1)
        self.assertFalse(partner.env.su)

    def test_user_finds_a_customer(self):
        """The address is known: that contact, and it stays as it is."""
        Booking = self.env["pan.appointment.booking"].with_user(self.planner)
        booking = Booking.create(
            {
                "type_id": self.kind.id,
                "start": at(4, 8),
                "contact_name": "C. Customer",
                "email": "CARLA@example.com",
            }
        )
        self.assertEqual(booking.partner_id, self.customer)
        self.assertEqual(self.customer.name, "Carla Customer")
        self.assertEqual(booking.contact_name, "C. Customer")

    def test_employee_makes_no_customer(self):
        """Not even one that is left behind when it is refused."""
        with patch.object(type(self.env["res.partner"]), "create") as create:
            with self.assertRaises(AccessError):
                self.env["pan.appointment.booking"].with_user(self.ann).create(
                    {
                        "type_id": self.kind.id,
                        "start": at(4, 8),
                        "contact_name": "Nina",
                    }
                )
        create.assert_not_called()

    def test_rights_give_nothing_on_contacts(self):
        contacts = self.env.ref("base.group_partner_manager")
        for user in (self.planner, self.boss):
            self.assertNotIn(contacts, user.all_group_ids)
