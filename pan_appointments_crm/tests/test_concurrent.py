# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.addons.pan_appointments.tests import test_concurrent
from odoo.tests import tagged


@tagged("post_install", "-at_install")
class TestConcurrentCrm(test_concurrent.TestConcurrent):
    """Two at the same moment, each in a transaction of their own."""

    def setUp(self):
        super().setUp()
        with self.transaction() as env:
            kinds = env["pan.appointment.type"].browse([self.person, self.two])
            kinds.write({"create_opportunity": True})

    def clean(self):
        with self.transaction() as env:
            env["crm.lead"].search([("name", "like", self.name)]).unlink()
        super().clean()

    def leads(self, env):
        return env["crm.lead"].search_count([("name", "like", self.name)])

    def test_confirmed_twice(self):
        """Two colleagues press Confirm: one opportunity."""
        with self.transaction() as env:
            env["pan.appointment.type"].browse(self.person).auto_confirm = False
            booking_id = self.book(self.person)(env)

        def confirm(env):
            env["pan.appointment.booking"].browse(booking_id).action_confirm()
            return 1

        self.assertEqual(self.together(confirm, confirm), [1, 1])
        with self.transaction() as env:
            self.assertEqual(self.leads(env), 1)
            self.assertTrue(
                env["pan.appointment.booking"].browse(booking_id).opportunity_id
            )

    def test_two_customers_one_time(self):
        results = self.together(*[self.book(self.person)] * 2)
        self.assertEqual(sum(isinstance(r, int) for r in results), 1, results)
        with self.transaction() as env:
            self.assertEqual(self.leads(env), 1, "None for who was refused")

    def test_two_customers_of_one_salesperson(self):
        with self.transaction() as env:
            kind = env["pan.appointment.type"].browse(self.two)
            kind.same_salesperson = True
            env["res.partner"].browse(self.partner_id).user_id = kind.user_ids[1]
        results = self.together(*[self.book(self.two)] * 2)
        self.assertTrue(all(isinstance(r, int) for r in results), results)
        with self.transaction() as env:
            bookings = env["pan.appointment.booking"].browse(results)
            self.assertEqual(len(bookings.user_id), 2)
            self.assertEqual(len(bookings.opportunity_id), 2)

    def test_somebody_new_twice(self):
        """Two bookings with an address nobody knows: one contact."""

        def book(env):
            kind = env["pan.appointment.type"].browse(self.two)
            Booking = env["pan.appointment.booking"]
            values = {
                "contact_name": f"{self.name} new",
                "email": f"{self.name.split()[1]}@example.com",
            }
            partner = Booking._find_customer(kind, values)
            values["partner_id"] = partner.id
            return Booking._book_online(kind, self.start, None, 1, values).id

        results = self.together(book, book)
        self.assertTrue(all(isinstance(r, int) for r in results), results)
        with self.transaction() as env:
            bookings = env["pan.appointment.booking"].browse(results)
            self.assertEqual(len(bookings.partner_id), 1)
