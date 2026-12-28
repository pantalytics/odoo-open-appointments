# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
import re
from datetime import timedelta

from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged

from .online import OnlineCase

SITES = "www.example.com"
ANCESTORS = "frame-ancestors https://www.example.com https://example.com"


@tagged("post_install", "-at_install")
class TestEmbedSites(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kind = cls.env["pan.appointment.type"].create({"name": 'A "quoted" <b>'})
        cls.link = cls.env["pan.appointment.invite"].create(
            {"type_ids": cls.kind.ids, "short_code": "frame"}
        )

    def _sources(self, text):
        self.link.embed_sites = text
        return self.link._get_embed_sources()

    def test_what_somebody_types_is_what_a_browser_compares(self):
        self.assertFalse(self._sources(False))
        both = ["https://example.com", "https://www.example.com"]
        self.assertEqual(self._sources("Example.com"), both)
        self.assertEqual(self._sources("https://example.com/contact?a=1"), both)
        self.assertEqual(self._sources("example.com, www.example.com"), both)
        self.assertEqual(self._sources("*.example.com"), ["https://*.example.com"])
        self.assertEqual(
            self._sources("http://localhost:8080"), ["http://localhost:8080"]
        )
        self.assertEqual(
            self._sources("bücher.example")[0], "https://xn--bcher-kva.example"
        )

    def test_nothing_else_gets_into_the_header(self):
        for text in (
            "*",
            "*.com",
            "https:",
            "example",
            "'self'",
            "example.com;script-src https://*",
            "javascript://example.com",
            "https://user@example.com",
            "https://example.com:99999",
            "exa_mple.com",
            "a.*.com",
        ):
            with self.subTest(text), self.assertRaises(ValidationError):
                self.link.embed_sites = text

    def test_html_to_copy(self):
        self.assertFalse(self.link.embed_html)
        self.link.embed_sites = SITES
        html = self.link.embed_html
        self.assertIn(f'src="{self.link.get_base_url()}/book/embed/frame"', html)
        self.assertIn("A &#34;quoted&#34; &lt;b&gt;", html)
        self.assertNotIn(self.link.token, html)
        self.assertNotIn("{{", html)
        # Not before it is saved: who then presses Close has HTML for a frame that stays empty
        typed = self.link.new({"embed_sites": "shop.example.com"}, origin=self.link)
        self.assertFalse(typed.embed_html)


@tagged("post_install", "-at_install")
class TestEmbed(OnlineCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.kind.is_published = False
        cls.link = cls.env["pan.appointment.invite"].create(
            {"type_ids": cls.kind.ids, "short_code": "frame", "embed_sites": SITES}
        )
        cls.plain = cls.env["pan.appointment.invite"].create(
            {"type_ids": cls.kind.ids, "short_code": "plain"}
        )

    def _framable(self, page):
        self.assertEqual(page.headers["Content-Security-Policy"], ANCESTORS)
        self.assertNotIn("X-Frame-Options", page.headers)

    def _closed(self, page):
        policy = page.headers["Content-Security-Policy"]
        self.assertEqual(policy, "frame-ancestors 'self'")
        self.assertEqual(page.headers["X-Frame-Options"], "SAMEORIGIN")

    def _details(self, link=None, **more):
        params = {"invite": (link or self.link).token, "start": self.text, **more}
        return self.url_open(f"/appointments/{self.kind.id}/details", params=params)

    def _send(self, page, **data):
        hidden = dict(
            re.findall(r'<input type="hidden" name="(\w+)" value="([^"]*)"', page.text)
        )
        action = re.search(r'action="([^"]+/book[^"]*)"', page.text)[1]
        return self.url_open(
            action, data={**hidden, "name": "Carla", "email": "carla@example.com", **data}
        )  # fmt: skip

    def test_only_a_link_with_websites_goes_in_a_frame(self):
        self.assertEqual(self.url_open("/book/embed/plain").status_code, 404)
        self.assertEqual(self.url_open("/book/embed/nothing").status_code, 404)
        page = self.url_open("/book/embed/frame")
        self.assertIn("o_pan_pick", page.text)
        self.assertIn("o_pan_framed", page.text)
        self.assertNotIn("<header", page.text)
        self.assertNotIn("<footer", page.text)
        self._framable(page)
        # Asking for it is not enough
        self._closed(self._details(self.plain, embed=1))
        self._closed(self._details())
        self.link.active = False
        self.assertEqual(self.url_open("/book/embed/frame").status_code, 404)

    def test_every_other_page_stays_out_of_a_frame(self):
        self.kind.is_published = True
        self._closed(self.url_open("/appointments"))
        self._closed(self.url_open(f"/appointments/{self.kind.id}?embed=1"))
        self._closed(self.url_open("/book/frame"))
        done = self._book()
        self.assertIn("Booked", done.text)
        self._closed(done)
        token = self._bookings().token
        self._closed(self.url_open(f"/appointments/booking/{token}?embed=1"))
        self._closed(self.url_open(f"/appointments/booking/{token}/move?embed=1"))

    def test_more_types_in_a_frame(self):
        self.link.type_ids += self._type(name="Second", is_published=False)
        page = self.url_open("/book/embed/frame")
        self._framable(page)
        address = re.search(rf'href="(/appointments/{self.kind.id}[^"]*)"', page.text)
        self._framable(self.url_open(address[1].replace("&amp;", "&")))

    def test_booking_without_a_cookie(self):
        self.opener.cookies.clear()
        page = self._details(embed=1)
        self._framable(page)
        self.assertNotIn("csrf_token&#34;", page.text)
        self.assertNotIn("session_id", page.headers.get("Set-Cookie", ""))
        self.opener.cookies.clear()
        done = self._send(page)
        self.assertIn("Booked", done.text)
        self._framable(done)
        booking = self._bookings()
        self.assertEqual(booking.invite_id, self.link)
        # What changes it is not in the frame, but in a window of its own
        self.assertNotIn(f"/{booking.token}/cancel", done.text)
        self.assertNotIn(f"/{booking.token}/move", done.text)
        self.assertRegex(done.text, r'target="_blank"[^>]*>Move or Cancel')
        self.assertNotIn("session_id", self.opener.cookies)
        # Sent twice is one booking
        self._send(page)
        self.assertEqual(len(self._bookings()), 1)

    def test_wrong_input_stays_in_the_frame(self):
        page = self._send(self._details(embed=1), name="")
        self._framable(page)
        self.assertIn("Fill in your name.", page.text)
        self.assertIn("carla@example.com", page.text)
        self.assertIn("Booked", self._send(page).text)

    def test_who_is_signed_in_is_not_known_in_a_frame(self):
        self.authenticate("ann-online", "ann-online")
        self.assertIn("ann-online@example.com", self._details().text)
        page = self._details(embed=1)
        self.assertNotIn("ann-online", page.text)
        self.assertIn("Booked", self._send(page, email="ann-online@example.com").text)
        booking = self._bookings()
        public = self.env.ref("base.public_user")
        self.assertEqual(booking.create_uid, public)
        self.assertNotIn(self.ann, booking.message_ids.create_uid)
        # And they are still signed in afterwards, on a day that is free
        self.start += timedelta(days=1)
        self.text = self.start.strftime("%Y-%m-%dT%H:%M")
        self.assertIn("ann-online@example.com", self._details().text)

    def test_the_door_without_a_token_is_only_for_a_frame(self):
        url = f"/appointments/{self.kind.id}/book"
        data = {
            "name": "Carla",
            "email": "carla@example.com",
            "start": self.text,
            "key": "0123456789",
            "invite": self.plain.token,
        }
        self.assertEqual(self.url_open(f"{url}/embed", data=data).status_code, 404)
        data["invite"] = self.link.token
        self.assertEqual(self.url_open(url, data=data).status_code, 400)
        data["embed"] = 1
        self.assertEqual(self.url_open(url, data=data).status_code, 400)
        self.assertFalse(self._bookings())
        self.assertIn("Booked", self.url_open(f"{url}/embed", data=data).text)

    def test_a_key_from_the_other_website(self):
        """Any website can open our form in the browser of a visitor, with what it likes filled in."""
        planted = "planted" * 4
        page = self.url_open(
            f"/appointments/{self.kind.id}/book/embed",
            data={
                "name": "",
                "start": self.text,
                "key": planted,
                "invite": self.link.token,
            },
        )
        self.assertIn("Fill in your name.", page.text)
        self.assertNotIn(planted, page.text)

    def test_times_in_the_language_of_the_page(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        dutch = self._times(invite=self.link.token, embed="1", lang="nl_NL")
        self.assertIn("ma", dutch["weekdays"])
        other = self._times(invite=self.link.token, embed="1", lang="xx_XX")
        self.assertIn("Mon", other["weekdays"])
