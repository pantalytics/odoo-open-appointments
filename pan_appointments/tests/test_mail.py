# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from datetime import timedelta

from freezegun import freeze_time

from odoo.exceptions import UserError
from odoo.fields import Command
from odoo.tests import tagged

from .common import AppointmentCase, at


@tagged("post_install", "-at_install")
class TestMail(AppointmentCase):
    """Everybody is told once, in their own language, on their own clock."""

    def _mails(self, partner=None):
        mails = (
            self.env["mail.mail"].sudo().search([("id", ">", self.last)], order="id")
        )
        if partner:
            mails = mails.filtered(lambda m: partner in m.recipient_ids)
        return mails

    def _subject(self, partner):
        """With ordinary spaces: Odoo and Babel do not agree about the one before AM."""
        return self._mails(partner).subject.replace("\u202f", " ")

    def setUp(self):
        super().setUp()
        self._mark()

    def _mark(self):
        self.env.flush_all()
        self.last = (
            self.env["mail.mail"].sudo().search([], limit=1, order="id desc").id or 0
        )

    def test_booked(self):
        booking = self._online()
        mail = self._mails(self.customer)
        self.assertEqual(len(mail), 1)
        self.assertEqual(
            self._subject(self.customer),
            "Booked: Advice Tuesday 2 March 2027, 09:00 AM - 10:00 AM",
        )
        self.assertIn(booking.token, mail.body_html)
        self.assertEqual(mail.attachment_ids.mapped("name"), ["appointment.ics"])
        self.assertIn("office@example.com", mail.email_from)
        colleague = self._mails(self.ann.partner_id)
        self.assertEqual(len(colleague), 1)
        self.assertNotIn(booking.token, colleague.body_html)

    def test_request_then_confirmed(self):
        self.kind.auto_confirm = False
        booking = self._online()
        self.assertIn("Request received", self._mails(self.customer).subject)
        self._mark()
        booking.with_context(pan_online=False).with_user(self.ann).action_confirm()
        self.assertIn("Booked", self._mails(self.customer).subject)
        # Ann did it herself
        self.assertFalse(self._mails(self.ann.partner_id))

    def test_moved(self):
        booking = self._online()
        self._mark()
        booking._move_online(at(2, 9), self.ann)
        self.assertEqual(
            self._subject(self.customer),
            "Moved: Advice Tuesday 2 March 2027, 10:00 AM - 11:00 AM",
        )

    def test_cancelled(self):
        booking = self._online()
        self._mark()
        booking._cancel("<b>Ill</b>")
        mail = self._mails(self.customer)
        self.assertIn("Cancelled", mail.subject)
        self.assertIn("&lt;b&gt;Ill", mail.body_html)
        self._mark()
        booking._cancel()
        self.assertFalse(self._mails())

    def test_nothing_after_a_note(self):
        booking = self._online()
        self._mark()
        booking.note = "Something"
        booking.phone = "0123456"
        self.assertFalse(self._mails())

    def test_guests_get_no_link(self):
        guest = self.env["res.partner"].create(
            {"name": "Gus", "email": "gus@example.com"}
        )
        booking = self._online(guest_ids=[Command.set(guest.ids)])
        mail = self._mails(guest)
        self.assertEqual(len(mail), 1)
        self.assertNotIn(booking.token, mail.body_html)
        self.assertNotIn("carla@example.com", mail.body_html)
        self.assertEqual(mail.recipient_ids, guest)

    def test_coming_is_cancelled_before_it_is_deleted(self):
        booking = self._online()
        with self.assertRaises(UserError):
            booking.unlink()
        booking._cancel()
        booking.unlink()

    def test_other_person(self):
        self.kind.user_ids |= self.bob
        booking = self._online()
        self._mark()
        booking.with_context(pan_online=False).user_id = self.bob
        self.assertIn("With somebody else", self._mails(self.ann.partner_id).subject)
        self.assertIn("New appointment", self._mails(self.bob.partner_id).subject)
        self.assertFalse(self._mails(self.customer))

    def test_past_is_not_told(self):
        booking = self._online()
        self._mark()
        with freeze_time(at(5, 8)):
            booking.unlink()
        self.assertFalse(self._mails())

    def test_language_and_clock_of_the_customer(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self._online(lang="nl_NL", tz="America/New_York")
        self.assertIn(
            "dinsdag 2 maart 2027, 03:00 - 04:00", self._mails(self.customer).subject
        )

    def test_own_template(self):
        template = self.env.ref("pan_appointments.mail_booked").copy(
            {"subject": "Ours"}
        )
        self.kind.booked_template_id = template
        self._online()
        self.assertEqual(self._mails(self.customer).subject, "Ours")

    def test_without_address(self):
        self.customer.email = False
        self._online(email=False)
        self.assertFalse(self._mails(self.customer))

    def test_reminder_once_and_ours(self):
        alarm = self.env["calendar.alarm"].create(
            {
                "name": "1 hour",
                "alarm_type": "email",
                "duration": 1,
                "interval": "hours",
            }
        )
        self.kind.reminder_ids = alarm
        booking = self._online()
        self._mark()
        cron = self.env.ref("calendar.ir_cron_scheduler_alarm")
        cron.lastcall = at(2, 6, 55)
        with freeze_time(at(2, 7, 1)):
            self.env["calendar.alarm_manager"].with_context(
                lastcall=at(2, 6, 55)
            )._send_reminder()
        mail = self._mails(self.customer)
        self.assertEqual(len(mail), 1)
        self.assertIn("Reminder", mail.subject)
        self.assertIn(booking.token, mail.body_html)

    def test_no_reminder_for_a_request(self):
        self.kind.write(
            {"auto_confirm": False, "reminder_ids": [Command.create(
                {"name": "1 hour", "alarm_type": "email", "duration": 1, "interval": "hours"})]}
        )  # fmt: skip
        booking = self._online()
        self.assertFalse(booking.event_id.alarm_ids)
        booking.action_confirm()
        self.assertTrue(booking.event_id.alarm_ids)

    def test_odoo_sends_nothing_about_the_meeting(self):
        self._online()
        subjects = self._mails().mapped("subject")
        self.assertEqual(len(subjects), 2, subjects)
        self.assertGreater(at(2, 9) - at(2, 8), timedelta())
