# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from datetime import timedelta
from urllib.parse import urlparse

from odoo.tests import tagged
from odoo.tools import mute_logger

from .online import OnlineCase


@tagged("post_install", "-at_install")
class TestOldLink(OnlineCase):
    """The link in a mail from before the move from Enterprise."""

    def _imported(self, **vals):
        """As Migrate makes it: the booking has the token of its meeting."""
        event = self.env["calendar.event"].create(
            {"name": "Pia", "start": self.start, "stop": self.start + timedelta(hours=1),
             "user_id": self.ann.id, "access_token": "0123456789abcdef" * 2}
        )  # fmt: skip
        partner = self.env["res.partner"].create(
            {"name": "Pia", "email": "pia@example.com"}
        )
        Booking = self.env["pan.appointment.booking"].sudo()
        booking = Booking.with_context(pan_appointment_import=True).create(
            {
                "type_id": self.kind.id,
                "partner_id": partner.id,
                "user_id": self.ann.id,
                "start": event.start,
                "stop": event.stop,
                "event_id": event.id,
                "token": event.access_token,
                **vals,
            }
        )
        return booking.with_context(pan_appointment_import=False)

    def test_link_from_before(self):
        """The address in a mail that Enterprise sent. Opening it changes nothing, the buttons on our page do."""
        booking = self._imported()
        link = f"/calendar/view/{booking.event_id.access_token}?partner_id=1"
        for _twice in range(2):
            page = self.url_open(link)
            self.assertEqual(page.status_code, 200)
            self.assertIn("Cancel Appointment", page.text)
            self.assertTrue(urlparse(page.url).path.startswith("/appointments/booking"))
        self.env.invalidate_all()
        self.assertEqual((booking.state, booking.start), ("booked", self.start))
        self.assertTrue(booking.event_id.active)
        first = self.url_open(link, allow_redirects=False)
        self.assertEqual(first.headers["Cache-Control"], "no-store")
        self.assertIn("noindex", first.headers["X-Robots-Tag"])
        action = re.search(r'action="([^"]+/cancel)"', page.text)[1]
        self._post(action)
        self.assertEqual(booking.state, "cancelled")
        self.assertIn("Cancelled", self.url_open(link).text)

    @mute_logger("odoo.http")
    def test_link_from_before_of_somebody_else(self):
        """Every wrong link gets the same answer, also one that a meeting has."""
        self._book()
        mine = self._bookings()
        mine.event_id.access_token = "a" * 32  # what guests have for the video call
        plain = self.env["calendar.event"].create(
            {"name": "Secret", "start": self.start, "stop": self.start,
             "access_token": "b" * 32}
        )  # fmt: skip
        for token in ("x", "%20", "False", "%C3%A9", "a" * 32, "b" * 32):
            page = self.url_open(f"/calendar/view/{token}")
            self.assertEqual(page.status_code, 404, token)
            self.assertNotIn(plain.name, page.text)

    @mute_logger("odoo.http")
    def test_link_from_before_stops_for_who_had_it(self):
        booking = self._imported(start=self.start + timedelta(hours=1),
                                 stop=self.start + timedelta(hours=2))  # fmt: skip
        link = f"/calendar/view/{booking.token}"
        booking.partner_id = self.env["res.partner"].create(
            {"name": "Olaf", "email": "olaf@example.com"}
        )
        self.assertEqual(self.url_open(link).status_code, 404)

    @mute_logger("odoo.http")
    def test_odoos_own_pages_of_a_meeting(self):
        booking = self._imported()
        attendee = self.env["calendar.attendee"].create(
            {"event_id": booking.event_id.id, "partner_id": booking.partner_id.id}
        )
        page = self.url_open(
            f"/calendar/meeting/view?token={attendee.access_token}&id={booking.event_id.id}"
        )
        self.assertEqual(page.status_code, 200)
        self.assertNotIn("o_pan_appointments", page.text)
        self.assertEqual(self.url_open("/calendar/meeting/view").status_code, 400)
