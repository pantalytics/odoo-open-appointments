# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from lxml import html

from odoo.addons.pan_appointments_website import uninstall_hook
from odoo.exceptions import UserError, ValidationError
from odoo.fields import Command
from odoo.tests import new_test_user, tagged

from .common import WebsiteCase


@tagged("post_install", "-at_install")
class TestWebsite(WebsiteCase):
    def _page(self, kind, **params):
        return self.url_open(f"/appointments/{kind.id}", params=params)

    def test_the_page_shows_what_is_for_this_website(self):
        page = self.url_open("/appointments").text
        self.assertIn("Everywhere", page)
        self.assertIn("Only Here", page)
        self.assertNotIn("Only There", page)
        self.assertNotIn("Hidden", page)
        self.assertEqual(self._page(self.kind).status_code, 200)
        self.assertEqual(self._page(self.mine).status_code, 200)
        self.assertEqual(self._page(self.other).status_code, 404)
        self.assertEqual(self._page(self.hidden).status_code, 404)

    def test_the_other_website(self):
        there = {"force_website": 1}
        self.other.is_published = True
        self.assertTrue(self.other.with_context(website_id=self.there.id)._is_on_page())
        self.assertFalse(self.mine.with_context(website_id=self.there.id)._is_on_page())
        Kind = self.env["pan.appointment.type"].with_context(website_id=self.there.id)
        self.assertEqual(
            Kind.search(Kind._get_page_domain()), self.kind | self.other, there
        )

    def test_another_company_is_not_on_the_page(self):
        company = self.env["res.company"].create({"name": "Second"})
        kind = self._type(name="Second Company", company_id=company.id)
        self.assertNotIn("Second Company", self.url_open("/appointments").text)
        with self.assertRaises(ValidationError):
            kind.website_id = self.here
        # Nor by its address, unless somebody shared it
        for path in ("", "/details", "/image/type/1"):
            page = self.url_open(f"/appointments/{kind.id}{path}?start={self.text}")
            self.assertEqual(page.status_code, 404, path)
        link = self.env["pan.appointment.invite"].create({"type_ids": kind.ids})
        page = self.url_open(f"/appointments/{kind.id}?invite={link.token}")
        self.assertIn("o_pan_pick", page.text)
        # On a website of its own company it is
        self.there.company_id = company
        there = kind.with_context(website_id=self.there.id)
        self.assertTrue(there._is_on_page())
        self.assertFalse(self.mine.with_context(website_id=self.there.id)._is_on_page())
        # Who is signed in with another company sees the page of the website all the same
        user = new_test_user(
            self.env, "second-company", company_id=company.id,
            company_ids=[Command.set(company.ids)],
        )  # fmt: skip
        self.authenticate(user.login, user.login)
        page = self.url_open("/appointments").text
        self.assertIn("Only Here", page)
        self.assertNotIn("Second Company", page)

    def test_a_link_works_on_every_website(self):
        link = self.env["pan.appointment.invite"].create({"type_ids": self.other.ids})
        self.assertEqual(
            link.url, f"https://elsewhere.example.com/book/{link.short_code}"
        )
        self.assertEqual(
            self.other.url,
            f"https://elsewhere.example.com/appointments/{self.other.id}",
        )
        page = self.url_open(f"/book/{link.short_code}")
        self.assertIn("o_pan_pick", page.text)
        self.assertEqual(page.headers["X-Robots-Tag"], "noindex, nofollow")
        link.type_ids += self.kind
        self.assertNotIn("elsewhere", link.url)

    def test_a_booking_goes_back_to_its_website(self):
        self._book(self.mine)
        booking = self._bookings(self.mine)
        self.assertEqual(booking.state, "booked")
        self.mine.website_id = self.there
        self.assertEqual(booking.get_base_url(), "https://elsewhere.example.com")
        # Taken to another website afterwards: the customer still reaches what they booked
        page = self.url_open(f"/appointments/booking/{booking.token}")
        self.assertIn("Booked", page.text)

    def test_site_map(self):
        urls = {
            p["loc"] for p in self.here.with_user(self.here.user_id)._enumerate_pages()
        }
        self.assertIn("/appointments", urls)
        self.assertIn(f"/appointments/{self.kind.id}", urls)
        self.assertIn(f"/appointments/{self.mine.id}", urls)
        for kind in (self.other, self.hidden):
            self.assertNotIn(f"/appointments/{kind.id}", urls)
        ours = [u for u in urls if u.startswith(("/appointments", "/book"))]
        self.assertEqual(len(ours), 3)

    def test_title_and_description_for_search_engines(self):
        self.kind.message_intro = (
            "<p>Talk to us &amp; get</p><p>" + "advice " * 40 + "</p>"
        )
        tree = html.fromstring(self._page(self.kind).content)
        self.assertEqual(tree.findtext(".//title"), f"Everywhere | {self.here.name}")
        found = tree.xpath("//meta[@name='description']/@content")[0]
        self.assertTrue(found.startswith("Talk to us & get advice"))
        self.assertLessEqual(len(found), 163)
        self.assertNotIn("X-Robots-Tag", self._page(self.kind).headers)
        self.kind.write(
            {"website_meta_title": "Our Title", "website_meta_description": "Our text"}
        )
        tree = html.fromstring(self._page(self.kind).content)
        self.assertEqual(tree.findtext(".//title"), "Our Title")
        self.assertEqual(
            tree.xpath("//meta[@name='description']/@content"), ["Our text"]
        )

    def test_who_has_the_switch(self):
        """On the page the website app reads from it whether somebody can publish."""

        def can(user, kind):
            self.authenticate(user.login, user.login)
            tree = html.fromstring(self._page(kind).content)
            return tree.get("data-main-object"), tree.get("data-can-publish")

        designer = "website.group_website_designer"
        manager = new_test_user(
            self.env, "web-manager", f"{designer},pan_appointments.group_manager"
        )
        editor = new_test_user(self.env, "web-editor", f"base.group_user,{designer}")
        page = f"pan.appointment.type({self.kind.id},)"
        self.assertEqual(can(manager, self.kind), (page, "True"))
        self.assertEqual(can(manager, self.hidden)[1], "True")
        self.assertEqual(can(editor, self.kind), (page, None))
        self.authenticate(None, None)
        tree = html.fromstring(self._page(self.kind).content)
        self.assertIsNone(tree.get("data-can-publish"))

        self.assertTrue(self.hidden.with_user(manager).website_publish_button())
        self.assertTrue(self.hidden.is_published)
        with self.assertRaises(UserError):
            self.hidden.with_user(editor).website_publish_button()

    def test_a_user_only_takes_their_own_off(self):
        user = new_test_user(self.env, "web-user", "pan_appointments.group_user")
        Kind = self.env["pan.appointment.type"].with_user(user)
        kind = Kind.create({"name": "Own", "category": "anytime", "tz": "UTC"})
        self.assertFalse(kind.can_publish)
        kind.sudo().is_published = True
        self.assertTrue(kind.can_publish)
        kind.is_published = False
        self.assertFalse(kind.can_publish)
        kind.write({"is_published": False, "name": "Mine"})
        self.assertEqual(kind.name, "Mine")
        for field in ("is_published", "website_published"):
            with self.assertRaises(UserError):
                kind[field] = True
            kind.invalidate_recordset()
        self.assertFalse(kind.is_published)

    def test_menu_once_per_website(self):
        menus = self.env["website.menu"].search([("url", "=", "/appointments")])
        for website in self.here | self.there:
            found = menus.filtered(lambda m: m.website_id == website)
            self.assertEqual(len(found), 1, website.name)
            self.assertEqual(found.parent_id, website.menu_id)
        # On the page of the website, for a visitor
        self.assertIn('href="/appointments"', self.url_open("/").text)
        uninstall_hook(self.env)
        self.assertFalse(menus.exists())

    def test_preview(self):
        admin = self.env.ref("base.user_admin")
        action = self.mine.with_user(admin).action_preview()
        self.assertEqual(action["tag"], "website_preview")
        self.assertEqual(action["params"]["path"], f"/appointments/{self.mine.id}")
        plain = self.mine.with_user(self.ann).action_preview()
        self.assertEqual(plain["url"], self.mine.url)
