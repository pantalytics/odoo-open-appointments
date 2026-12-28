# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from urllib.parse import urlsplit

from odoo.tests import tagged

from .online import OnlineCase


@tagged("post_install", "-at_install")
class TestVideoCall(OnlineCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kind.videocall = "discuss"

    def _follow(self, text):
        address = re.search(r'href="([^"]*/calendar/join_videocall/[^"]+)"', text)
        self.assertTrue(address, "No link to the call")
        # Only the path: the tests listen to another port than the address of the company
        self.opener.cookies.clear()
        return self.url_open(urlsplit(address[1]).path)

    def _is_call(self, page):
        self.assertEqual(page.status_code, 200)
        booking = self._bookings()
        channel = booking.event_id.videocall_channel_id
        self.assertTrue(channel)
        self.assertIn(f"/{channel.id}", urlsplit(page.url).path)
        self.assertIn("discuss", page.text)
        return channel

    def test_the_link_on_the_page_and_in_the_mail(self):
        page = self._book()
        channel = self._is_call(self._follow(page.text))
        mail = self.env["mail.mail"].search(
            [("recipient_ids", "in", self._bookings().partner_id.ids)], limit=1
        )
        # The same room, whoever comes first and by which link
        self.assertEqual(self._is_call(self._follow(mail.body_html)), channel)

    def test_after_moving(self):
        self._book()
        booking = self._bookings()
        first = booking.event_id.videocall_location
        later = max(self._free(self._times(token=booking.token)))
        self._post(f"/appointments/booking/{booking.token}/moved", start=later)
        self.assertEqual(booking.start.strftime("%Y-%m-%dT%H:%M"), later)
        self.assertEqual(booking.event_id.videocall_location, first)
        page = self.url_open(f"/appointments/booking/{booking.token}")
        self._is_call(self._follow(page.text))

    def test_after_cancelling(self):
        self._book()
        booking = self._bookings()
        self._post(f"/appointments/booking/{booking.token}/cancel")
        self.assertEqual(booking.state, "cancelled")
        page = self.url_open(f"/appointments/booking/{booking.token}")
        self.assertNotIn("join_videocall", page.text)
