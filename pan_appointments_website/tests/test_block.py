# Copyright 2026 Pantalytics B.V.
# License LGPL-3.0 or later (https://www.gnu.org/licenses/lgpl).
from odoo.tests import tagged

from .common import WebsiteCase


@tagged("post_install", "-at_install")
class TestBlock(WebsiteCase):
    def _block(self, *kinds, **params):
        ids = [getattr(k, "id", k) for k in kinds]
        return self.make_jsonrpc_request(
            "/appointments/block", {"type_ids": ids, **params}
        )

    def test_everything_that_is_on_the_page(self):
        for layout in ("cards", "list", "<b>", None, 7):
            text = self._block(layout=layout)
            self.assertIn("Everywhere", text)
            self.assertIn("Only Here", text)
            self.assertNotIn("Only There", text)
            self.assertNotIn("Hidden", text)
            self.assertIn(f'href="/appointments/{self.kind.id}"', text)

    def test_only_what_is_chosen_and_in_that_order(self):
        text = self._block(self.mine, self.kind)
        self.assertLess(text.index("Only Here"), text.index("Everywhere"))
        one = self._block(self.kind)
        self.assertNotIn("Only Here", one)
        self.assertIn("Choose a Time", one)

    def test_what_is_not_public_is_not_there(self):
        self.assertEqual(self._block(self.hidden, self.other), "")
        self.assertIn("Everywhere", self._block(self.hidden, self.kind))
        # Also not for a colleague: they would think that customers see it
        self.authenticate("admin", "admin")
        self.assertEqual(self._block(self.hidden), "")

    def test_unpublished_or_deleted_afterwards(self):
        """Never everything instead of what was chosen."""
        chosen = (self.kind, self.mine)
        self.kind.is_published = False
        text = self._block(*chosen)
        self.assertNotIn("Everywhere", text)
        self.assertIn("Only Here", text)
        gone = self.mine.id
        self.mine.unlink()
        self.assertEqual(self._block(gone), "")
        self.assertEqual(self._block("x", None, -1, 2**70), "")

    def test_picture_duration_and_place(self):
        pixel = b"iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg=="
        place = self.env["res.partner"].create({"name": "Head Office", "city": "Ghent"})
        self.kind.write({"image_1920": pixel, "location_id": place.id})
        for kinds in ((self.kind,), ()):
            for layout in ("cards", "list"):
                text = self._block(*kinds, layout=layout)
                self.assertIn(f"/appointments/{self.kind.id}/image/type/", text)
                self.assertIn("1 hour", text)
                self.assertIn("Head Office, Ghent", text)
        image = self.url_open(f"/appointments/{self.kind.id}/image/type/{self.kind.id}")
        self.assertEqual(image.status_code, 200)

    def test_in_the_language_of_the_page(self):
        self.env["res.lang"]._activate_lang("nl_NL")
        self.kind.with_context(lang="nl_NL").name = "Overal"
        self.assertIn("Overal", self._block(self.kind, lang="nl_NL"))
        self.assertIn("Everywhere", self._block(self.kind, lang="en_US"))
