# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.fields import Command
from odoo.tests import tagged

from .common import MailCase, at


@tagged("post_install", "-at_install")
class TestChanges(MailCase):
    """Several things changed at once: everybody hears once, and what is true for them."""

    def _subjects(self, partner=None, email=None):
        mails = self._mails(partner)
        if email:
            mails = mails.filtered(lambda m: email in (m.email_to or ""))
        return [m.subject.split(":")[0] for m in mails]

    def test_moved_online_has_to_be_confirmed_again(self):
        self.kind.auto_confirm = False
        booking = self._online()
        booking.action_confirm()
        self._mark()
        booking.with_context(pan_online=True).write(
            {"start": at(3, 8), "state": "request"}
        )
        mail = self._mails(self.customer)
        self.assertEqual(self._subjects(self.customer), ["Request received"])
        # The time that is in their calendar is not theirs any more
        self.assertIn("METHOD:CANCEL", mail.attachment_ids.raw.decode())
        self.assertNotIn("Moved", "".join(self._subjects(self.ann.partner_id)))

    def test_cancelled_goes_to_the_address_of_the_booking(self):
        booking = self._online(email="work@example.com")
        self._mark()
        booking.partner_id = self.other
        self.assertEqual(self._subjects(email="work@example.com"), ["Cancelled"])
        self.assertFalse(self._mails(self.customer))

    def test_other_person_and_confirmed(self):
        self.kind.user_ids |= self.bob
        self.kind.auto_confirm = False
        booking = self._online(user_id=self.ann.id)
        self._mark()
        booking.write({"user_id": self.bob.id, "state": "booked"})
        self.assertEqual(len(self._mails(self.bob.partner_id)), 1)
        self.assertEqual(len(self._mails(self.ann.partner_id)), 1)
        self.assertEqual(self._subjects(self.customer), ["Booked"])

    def test_other_person_and_cancelled(self):
        """Who never had it does not hear that it is over."""
        self.kind.user_ids |= self.bob
        booking = self._online(user_id=self.ann.id)
        self._mark()
        booking.write({"user_id": self.bob.id, "state": "cancelled"})
        self.assertFalse(self._mails(self.bob.partner_id))
        self.assertEqual(len(self._mails(self.ann.partner_id)), 1)

    def test_corrected_address(self):
        booking = self._online()
        token = booking.token
        self._mark()
        booking.email = "right@example.com"
        self.assertEqual(self._subjects(email="right@example.com"), ["Booked"])
        # Who has the mail that went wrong can do nothing with it
        self.assertNotEqual(booking.token, token)

    def test_guest_added_and_removed(self):
        booking = self._online()
        self._mark()
        booking.guest_ids = self.other
        self.assertEqual(self._subjects(self.other), ["Booked"])
        self.assertFalse(self._mails(self.customer))
        self._mark()
        booking.guest_ids = [Command.clear()]
        self.assertEqual(self._subjects(self.other), ["Cancelled"])

    def test_customer_becomes_guest(self):
        booking = self._online()
        self._mark()
        booking.write(
            {
                "partner_id": self.other.id,
                "guest_ids": [Command.set(self.customer.ids)],
                "start": at(3, 8),
            }
        )
        self.assertEqual(len(self._mails(self.customer)), 1)
        self.assertEqual(self._subjects(self.other), ["Booked"])

    def test_clock_of_the_new_customer(self):
        booking = self._online()
        self.other.tz = "America/New_York"
        booking.partner_id = self.other
        self.assertEqual(booking.tz, "America/New_York")
        form = self.env["pan.appointment.booking"].new({"type_id": self.kind.id})
        self.assertEqual(form.tz, self.kind.tz)
        form.partner_id = self.other
        self.assertEqual(form.tz, "America/New_York")

    def test_customer_who_chose_the_person_is_told(self):
        self.kind.user_ids |= self.bob
        booking = self._online(user_id=self.ann.id)
        self._mark()
        booking.user_id = self.bob
        self.assertFalse(self._mails(self.customer))
        self.kind.assign = "who_first"
        booking.user_id = self.ann
        self.assertEqual(self._subjects(self.customer), ["Booked"])
        self.assertIn("Ann", self._mails(self.customer).body_html)
